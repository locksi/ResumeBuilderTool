"""Assisted applications, kept edits, mode differences and automatic preparation."""

import pytest

from apps.applications import engine, routes
from apps.applications.models import ApplicationPolicy, CoverLetter
from apps.applications.policy import automation_reasons, policy_for
from apps.jobs import matching
from apps.resumes.services import save_version
from tests.conftest import make_job

OSC_TEXT = (
    "Email: communications@osc.gov.jm\nDuties of the post.\nApplications, accompanied by resumes, should be submitted no later than "
    "Thursday, 31st December, 2099, to:\nSenior Director\nMinistry of X\nKingston\nEmail: recruitment@mfaft.gov.jm\n"
)


@pytest.mark.django_db
def test_routes_say_how_and_why(org, settings):
    settings.AUTOMATION_ALLOWED_HOSTS = ["mock.test"]
    greenhouse = routes.route_for(make_job(org, url="https://boards.greenhouse.io/x/jobs/1"))
    assert (greenhouse.method, greenhouse.platform) == ("website", "Greenhouse") and "employer's own API key" in greenhouse.why
    assert routes.route_for(make_job(org, title="B", url="https://mock.test/apply")).method == "automated_form"
    assert routes.application_email(OSC_TEXT) == "recruitment@mfaft.gov.jm"
    assert routes.application_email("Questions? Email press@example.com") == ""


@pytest.mark.django_db
def test_prepare_keeps_edits_and_flags_unsupported_ones(alex, org, settings):
    application = engine.prepare(engine.create_application(alex, make_job(org)))
    first = application.resume_version
    letter = CoverLetter.objects.create(
        candidate=alex, job=application.job, number=2, text="I hold a doctorate.", meta={"source": "user_edited"}
    )
    resume = first.resume
    resume.draft = {**resume.draft, "header": {**resume.draft["header"], "headline": "My own headline"}}
    resume.save()
    mine = save_version(resume, note="mine")
    again = engine.prepare(application)
    assert again.resume_version == mine and again.cover_letter == letter
    assert any("doctorate" in r and "cover letter" in r for r in again.review_reasons)
    assert again.state == "REVIEW_REQUIRED"
    assert engine.prepare(again).resume_version == mine  # still kept on the next round
    fresh = engine.prepare(again, regenerate=True)
    assert fresh.resume_version != mine and fresh.cover_letter != letter


@pytest.mark.django_db
def test_hybrid_is_stricter_than_automatic(alex, org):
    job = make_job(org, description="Requirements\n- Linux\nPreferred\n- Underwater welding\n")
    application = engine.create_application(alex, job)
    matching.match(alex, job)
    policy = policy_for(alex)
    hybrid = automation_reasons(application)
    policy.mode = ApplicationPolicy.Mode.AUTOMATIC
    policy.save()
    automatic = automation_reasons(application)
    assert any(r.startswith("Hybrid mode") for r in hybrid) and not any(r.startswith("Hybrid mode") for r in automatic)


@pytest.mark.django_db
def test_automatic_preparation_is_opt_in_and_never_submits_without_the_gates(alex, org):
    job = make_job(org)
    matching.match(alex, job)
    policy = policy_for(alex)
    policy.min_match_score, policy.require_verified_eligibility = 0, False
    policy.save()
    assert engine.auto_prepare(alex) == 0
    policy.auto_prepare = True
    policy.save()
    assert engine.auto_prepare(alex) == 1 and engine.auto_prepare(alex) == 0
    assert alex.applications.get().state == "REVIEW_REQUIRED"


@pytest.mark.django_db
def test_assisted_page_email_draft_and_recorded_proof(alex, org, user, client_for):
    job = make_job(org, description=OSC_TEXT + "\nRequirements\n- Linux\n", url="https://osc.gov.jm/x.pdf")
    application = engine.prepare(engine.create_application(alex, job))
    client = client_for(user)
    page = client.get(f"/applications/{application.pk}/").content.decode()
    assert "Apply yourself" in page and "recruitment@mfaft.gov.jm" in page
    draft = client.get(f"/applications/{application.pk}/email-draft/")
    assert b"To: recruitment@mfaft.gov.jm" in draft.content and b"X-Unsent: 1" in draft.content and b".pdf" in draft.content
    with pytest.raises(engine.ApplicationError):
        engine.record_manual_submission(application, user, proof=b"<script>")
    from django.core.files.uploadedfile import SimpleUploadedFile

    client.post(
        f"/applications/{application.pk}/do/",
        {"action": "manual_submitted", "reference": "R-1", "note": "sent", "proof": SimpleUploadedFile("p.png", b"\x89PNG data")},
    )
    application.refresh_from_db()
    assert application.state == "AWAITING_RESPONSE" and application.confirmation_reference == "R-1"
    assert application.evidence.get(kind="user_reported").screenshot_path.endswith(".png")
