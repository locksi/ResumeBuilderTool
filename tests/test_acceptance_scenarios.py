"""M30: Phase 3 acceptance scenarios A-J. External parties are local stand-ins; nothing leaves the machine.

E (the browser extension filling a mock form) is test_extension.py::test_pair_assess_prepare_and_fill_without_submitting.
I (concurrent workers) is test_concurrency.py::test_one_application_is_sent_once_however_many_workers_pick_it_up.
"""

from pathlib import Path

import pytest
from django.urls import reverse

from apps.ai_engine.schemas import RewrittenBullets
from apps.applications import engine
from apps.applications.models import ApplicationPolicy
from apps.ats_engine import optimizer
from apps.candidates.models import Candidate, CandidateConsent, Employment, Skill
from apps.core.storage import read_private
from apps.documents.files import extract_text
from apps.jobs import ingest
from apps.jobs.models import JobSource
from apps.jobs.raw import RawJob
from apps.notifications import inbox
from apps.resumes.services import create_resume, export_version
from tests.conftest import consent, make_job
from tests.smtp_server import Mailbox
from tests.test_email_applications import prepared, ready, vacancy  # noqa: F401 - fixture

pytestmark = pytest.mark.django_db
RESUME = Path(__file__).resolve().parent.parent / "fixtures" / "acceptance" / "resume.txt"


def exported_text(version, fmt):
    export = export_version(version, fmt)
    assert export.validation["ok"], export.validation
    return extract_text(fmt, read_private(export.path))[0]


def test_a_an_uploaded_resume_becomes_verified_pdf_and_docx(client, user, org):
    client.force_login(user)
    candidate = Candidate.objects.create(organization=org, full_name="Marsha-Gay Campbell", country="JM")
    upload = RESUME.open("rb")
    response = client.post(reverse("upload", args=[candidate.pk]), {"files": upload})
    review = client.get(response.url)
    data = review.context["data"]
    form = {f"use_contact_{k}": "1" for k in data["contact"]} | {f"contact_{k}": v for k, v in data["contact"].items()}
    for group in ("employment", "education", "certifications", "skills"):
        form |= {f"use_{group}_{i}": "1" for i in range(len(data.get(group, [])))}
    client.post(response.url, form)
    assert Employment.objects.filter(candidate=candidate).count() == 2
    version = create_resume(candidate, "Optimised", user=user).versions.first()
    for fmt in ("pdf", "docx"):
        text = exported_text(version, fmt)
        for expected in ("Marsha-Gay Campbell", "Logistics Coordinator", "Blue Harbour Freight", "Inventory management"):
            assert expected in text, (fmt, expected)


def test_b_manual_entry_produces_a_resume_from_scratch(client, user, org):
    client.force_login(user)
    client.post(reverse("candidate_create"), {"full_name": "Dwayne Reid", "country": "JM"})
    candidate = Candidate.objects.get(full_name="Dwayne Reid")
    response = client.post(
        reverse("section_new", args=[candidate.pk, "employment"]),
        {
            "title": "IT Technician",
            "employer": "Hope Bay Clinic",
            "kind": "work",
            "start_date": "2022-01-01",
            "is_current": "on",
            "status": "USER_CONFIRMED",
        },
    )
    assert response.status_code == 302, response.context["form"].errors
    client.post(
        reverse("section_new", args=[candidate.pk, "skills"]), {"name": "Windows Server", "level": "proficient", "status": "USER_CONFIRMED"}
    )
    assert Employment.objects.filter(candidate=candidate).exists() and Skill.objects.filter(candidate=candidate).exists()
    response = client.post(reverse("resume_create"), {"candidate": str(candidate.pk), "name": "From scratch"})
    version = candidate.resumes.get().versions.first()
    assert response.status_code == 302
    text = exported_text(version, "pdf")
    assert "IT Technician" in text and "Hope Bay Clinic" in text and "Windows Server" in text


def test_c_discovered_remote_vacancies_get_tailored_packages(alex, org, monkeypatch, queued):
    found = [
        RawJob(
            str(n),
            title,
            company,
            "Remote - Worldwide",
            f"Work from anywhere in the world.\nResponsibilities\n- {duty}\nRequirements\n- Linux\n- {tool}",
            f"https://board.example/{n}",
            is_remote=True,
        )
        for n, (title, company, duty, tool) in enumerate(
            [
                ("Linux Support Engineer", "Cay Hosting", "Support Linux servers and answer tickets.", "Bash"),
                ("Infrastructure Engineer", "Reef Cloud", "Automate provisioning with Ansible.", "Ansible"),
            ]
        )
    ]
    monkeypatch.setattr(ingest, "fetch", lambda *args: found)
    source = JobSource.objects.create(organization=org, kind="greenhouse", identifier="stand-in")
    assert ingest.sync_source(source)["created"] == 2
    packages = [engine.prepare(engine.create_application(alex, job)) for job in source.jobs.order_by("company")]
    for application in packages:
        assert application.eligibility in ("ELIGIBLE", "LIKELY_ELIGIBLE")
        assert {d.kind for d in application.documents.all()} == {"resume", "cover_letter"}
        assert application.state == "REVIEW_REQUIRED" and not queued
    assert packages[0].cover_letter.text != packages[1].cover_letter.text


def test_d_an_email_application_is_delivered_to_the_development_mailbox(ready, user):  # noqa: F811
    with Mailbox() as mailbox:
        application = prepared(ready, user, mailbox)
        engine.approve(application, user)
        assert engine.submit(application.pk) == "sent"
    assert len(mailbox.messages) == 1 and b"careers@acmehosting.com" in mailbox.messages[0]


def test_f_a_recruiter_reply_updates_the_application(alex, org):
    consent(alex, "email_monitoring")
    application = engine.create_application(alex, make_job(org, company="Northstar Labs"))
    type(application).objects.filter(pk=application.pk).update(state="AWAITING_RESPONSE", submitted_at="2026-12-01T00:00:00Z")
    inbox.ingest(
        alex, "hr@northstarlabs.example", "Infrastructure Engineer at Northstar Labs", "We would like to invite you to an interview."
    )
    application.refresh_from_db()
    assert application.state == "INTERVIEW_REQUESTED"


def test_g_an_invented_qualification_never_reaches_the_submitted_resume(alex, org, monkeypatch, queued):
    def inventing_model(task, payload, schema, **kwargs):
        bullets = [f"{b.rstrip('.')} as a Red Hat Certified Architect managing 40 engineers." for b in payload["bullets"]]
        return RewrittenBullets(bullets=bullets), {"provider": "stand-in"}

    monkeypatch.setattr(optimizer.gateway, "complete", inventing_model)
    application = engine.prepare(engine.create_application(alex, make_job(org)))
    document = application.documents.get(kind="resume")
    text = extract_text("pdf", read_private(document.path))[0]
    assert "Architect" not in text and "40 engineers" not in text
    assert application.report["ai"]["bullets_rejected"]


def test_h_a_jamaican_is_excluded_from_us_only_remote_and_kept_for_worldwide(alex, org, queued):
    us = engine.prepare(engine.create_application(alex, make_job(org, location="Remote - US", company="Only US")))
    anywhere = engine.prepare(engine.create_application(alex, make_job(org)))
    assert alex.country == "JM"
    assert us.state == "INELIGIBLE" and not us.documents.exists()
    assert anywhere.eligibility in ("ELIGIBLE", "LIKELY_ELIGIBLE")


def test_j_authorisation_withdrawn_while_queued_stops_the_submission(client, alex, org, user, queued, settings):
    settings.AUTOMATION_ALLOWED_HOSTS = ["127.0.0.1:9"]
    consent(alex)
    ApplicationPolicy.objects.filter(candidate=alex).update(
        mode="automatic", automatic_submission_enabled=True, dry_run=False, min_ats_score=0, min_match_score=0
    )
    application = engine.prepare(engine.create_application(alex, make_job(org, url="http://127.0.0.1:9/apply")))
    assert application.state == "QUEUED", application.review_reasons
    client.force_login(user)
    client.post(reverse("consent", args=[alex.pk, CandidateConsent.Kind.AUTO_SUBMIT]), {})
    assert engine.submit(application.pk) == "blocked"
    application.refresh_from_db()
    assert application.state == "REVIEW_REQUIRED" and not application.attempts.exists()
    assert "Candidate has not consented to automatic submission" in application.review_reasons


def test_j_email_permission_withdrawn_after_approval_sends_nothing(client, ready, user):  # noqa: F811
    with Mailbox() as mailbox:
        application = prepared(ready, user, mailbox)
        engine.approve(application, user)
        client.force_login(user)
        client.post(reverse("consent", args=[ready.pk, CandidateConsent.Kind.SEND_EMAIL]), {})
        engine.submit(application.pk)
    application.refresh_from_db()
    assert not mailbox.messages and application.state == "REVIEW_REQUIRED"
