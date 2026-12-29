import datetime as dt

import pytest
from django.utils import timezone

from apps.accounts import services
from apps.analytics import metrics
from apps.analytics.preparation import interview_pack, skill_gaps
from apps.applications import engine
from apps.applications.models import Application
from apps.core.logging import redact
from apps.jobs import matching
from tests.conftest import make_job

pytestmark = pytest.mark.django_db


def test_full_workflow_through_the_web(client_for, user, org, queued):
    client = client_for(user)
    response = client.post("/candidates/new/", {"full_name": "Riley Test", "email": "riley@example.com", "country": "JM"})
    pk = response.url.split("/")[2]
    upload = __import__("django.core.files.uploadedfile", fromlist=["x"]).SimpleUploadedFile(
        "cv.txt",
        b"Riley Test\nriley@example.com\nExperience\nSystem Administrator - Old Co\nJan 2019 - Present\n- Administered Linux servers with Ansible and Docker.\nSkills\nLinux, Ansible, Docker, Python",
    )
    response = client.post(f"/candidates/{pk}/upload/", {"files": upload})
    review = client.get(response.url)
    assert review.status_code == 200 and b"Old Co" in review.content
    posted = {
        "use_employment_0": "on",
        "employment_0_title": "System Administrator",
        "employment_0_employer": "Old Co",
        "employment_0_start_date": "2019-01-01",
        "employment_0_bullets": "Administered Linux servers with Ansible and Docker.",
    }
    posted |= {f"use_skills_{i}": "on" for i in range(4)}
    assert client.post(response.url, posted).status_code == 302
    client.post(
        "/jobs/import/",
        {
            "title": "Linux Engineer",
            "company": "New Co",
            "location": "Remote - Worldwide",
            "description": "Requirements\n- Linux\n- Ansible\n- Docker",
        },
    )
    job = org.jobs.get()
    assert client.get(f"/jobs/{job.pk}/").status_code == 200
    response = client.post(f"/candidates/{pk}/apply/{job.pk}/")
    page = client.get(response.url)
    assert b"REVIEW_REQUIRED" in page.content
    for url in (
        "/",
        "/candidates/",
        f"/candidates/{pk}/",
        "/resumes/",
        "/ats/",
        "/jobs/",
        "/jobs/recommended/",
        "/applications/?queue=1",
        "/applications/messages/",
        "/letters/",
        "/preparation/",
        "/analytics/?group=country",
        "/notifications/",
        "/settings/",
        "/administration/",
        f"/candidates/{pk}/edit/preferences/",
        f"/candidates/{pk}/edit/policy/",
        f"/candidates/{pk}/employment/new/",
        f"/candidates/{pk}/interview/{job.pk}/",
    ):
        assert client.get(url).status_code == 200, url


def test_resume_editor_autosave_and_ats_page(client_for, user, alex, job):
    client = client_for(user)
    response = client.post("/resumes/new/", {"candidate": str(alex.pk), "template": "technical"})
    editor = response.url
    assert client.get(editor).status_code == 200
    saved = client.post(
        editor + "autosave/", {"headline": "<script>alert(1)</script>", "s0_text": "Uses Kubernetes daily.", "template": "technical"}
    )
    assert b"Unsupported skill" in saved.content
    preview = client.get(editor + "preview/")
    assert b"<script>alert" not in preview.content and b"&lt;script&gt;" in preview.content
    client.post(editor + "do/down/", {"index": "0"})
    client.post(editor + "do/save/", {"note": "v2"})
    resume = alex.resumes.get()
    assert resume.versions.count() == 2 and resume.draft["sections"][1]["type"] == "summary"
    result = client.post("/ats/", {"job": str(job.pk), "version": str(resume.versions.first().pk), "optimise": "on"})
    assert result.status_code == 200 and b"Before" in result.content


def test_api_flow_and_schema(client_for, user, alex, job, queued):
    client = client_for(user)
    body = {"candidate": str(alex.pk), "job": str(job.pk)}
    created = client.post("/api/v1/applications/", body)
    assert created.status_code == 201 and created.json()["state"] == "REVIEW_REQUIRED"
    assert client.post("/api/v1/applications/", body).status_code == 200, "idempotent"
    pk = created.json()["id"]
    assert client.post(f"/api/v1/applications/{pk}/approve/").json()["state"] == "QUEUED"
    conflict = client.post(f"/api/v1/applications/{pk}/approve/")
    assert conflict.status_code == 409 and conflict.json()["error"]["request_id"]
    assert client.get(f"/api/v1/jobs/{job.pk}/match/{alex.pk}/").json()["eligibility"]["status"] == "ELIGIBLE"
    assert client.get("/api/v1/analytics/").json()["counts"]["jobs_discovered"] >= 1
    assert client.get(f"/api/v1/candidates/{alex.pk}/facts/").json()["skills"]
    assert client.get("/api/v1/schema/").status_code == 200
    client.logout()
    assert client.get("/api/v1/candidates/").status_code in (401, 403)


def test_auth_rate_limit_mfa_csrf_and_headers(client, user):
    from django.test import Client

    strict = Client(enforce_csrf_checks=True)
    assert strict.post("/accounts/login/", {"email": user.email, "password": "x"}).status_code == 403
    response = client.get("/accounts/login/")
    assert "script-src 'self'" in response["Content-Security-Policy"] and response["X-Frame-Options"] == "DENY"
    secret = services.new_totp_secret()
    user.totp_secret_encrypted = services.encrypt(secret)
    user.save()
    good = {"email": user.email, "password": "correct-horse-battery"}
    assert client.post("/accounts/login/", good).status_code == 200
    import pyotp

    assert client.post("/accounts/login/", {**good, "code": pyotp.TOTP(secret).now()}).status_code == 302
    assert client.post("/api/v1/token/", {"username": user.email, "password": good["password"]}).status_code == 403
    client.logout()
    for _ in range(9):
        last = client.post("/accounts/login/", {"email": user.email, "password": "wrong-password"})
    assert b"Too many attempts" in last.content


def test_register_and_verify(client, db):
    response = client.post("/accounts/register/", {"email": "New@Example.com", "password": "a-long-unusual-passphrase"})
    assert response.status_code == 302
    from apps.accounts.models import User

    user = User.objects.get(email="new@example.com")
    assert user.password.startswith("argon2")
    assert services.verify_email_token(services.verification_token(user))
    assert not services.verify_email_token("forged")


def test_health_and_protected_metrics(client, db, settings):
    assert client.get("/health/").json() == {"status": "ok"}
    assert client.get("/ready/").status_code == 200
    assert client.get("/metrics").status_code == 403
    settings.METRICS_TOKEN = "t0ken"
    assert b"careerpilot_applications" in client.get("/metrics", HTTP_AUTHORIZATION="Bearer t0ken").content


def test_log_redaction():
    out = redact("user a.b@example.com password=hunter2 key sk-ant-abcdefgh123 call +1 876 555 0101")
    for secret in ("a.b@example.com", "hunter2", "sk-ant-abcdefgh123", "555 0101"):
        assert secret not in out


def test_analytics_are_computed_from_records(alex, org):
    states = [("AWAITING_RESPONSE", 1), ("AWAITING_RESPONSE", 30), ("REJECTED", 30), ("INTERVIEW_REQUESTED", 2)]
    for i, (state, age) in enumerate(states):
        application = engine.create_application(alex, make_job(org, title=f"Role {i}", company=f"=cmd{i}"))
        Application.objects.filter(pk=application.pk).update(state=state, submitted_at=timezone.now() - dt.timedelta(days=age))
    rows = list(metrics.filtered([alex]))
    result = metrics.conversion(rows)
    assert result["submitted"] == 4 and result["too_recent_to_judge"] == 1
    assert (result["response"]["count"], result["response"]["of"]) == (2, 3)
    assert (result["interview"]["count"], result["interview"]["of"]) == (1, 3) and result["interview"]["insufficient_sample"]
    assert metrics.wilson(5, 10) == (23.7, 76.3)
    assert b"'=cmd0" in metrics.export(rows, "csv") and metrics.export(rows, "xlsx")[:2] == b"PK"


def test_skill_gaps_and_interview_pack(alex, org):
    job = make_job(org, description="Requirements\n- Kubernetes\n- Linux\nResponsibilities\n- Administer Linux servers.")
    matching.match(alex, job)
    assert "Kubernetes" in [g["term"] for g in skill_gaps(alex)]
    pack = interview_pack(alex, job)
    assert pack["gaps"] == ["Kubernetes"] and pack["star_outlines"][0]["action"] in alex.employment.first().bullets
