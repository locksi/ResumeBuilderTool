import json

import pytest
from django.core import mail

from apps.applications import engine, screening
from apps.applications.automation import host_allowed
from apps.applications.models import Application, ApplicationPolicy
from apps.applications.policy import hard_blocks, set_global_kill_switch
from apps.applications.states import TRANSITIONS, InvalidTransition, transition
from apps.notifications import inbox, service
from apps.notifications.models import NotificationOutbox
from tests.conftest import consent, make_job
from tests.mock_site import server as mock_site

pytestmark = pytest.mark.django_db


def test_state_machine_rejects_shortcuts(alex, job):
    application = engine.create_application(alex, job)
    for target in ("SUBMITTED_CONFIRMED", "SUBMITTING", "OFFER_RECEIVED"):
        with pytest.raises(InvalidTransition):
            transition(application, target, "test")
    assert "QUEUED" not in TRANSITIONS["SUBMISSION_UNCERTAIN"] and "SUBMITTING" not in TRANSITIONS["SUBMISSION_UNCERTAIN"]
    with pytest.raises(engine.ApplicationError):
        engine.create_application(alex, job)


def test_screening_classification(alex):
    ask = lambda q: screening.answer(q, alex)  # noqa: E731
    assert ask("What is your notice period?")["classification"] == "exact"
    assert ask("Are you authorised to work in Jamaica?")["answer"] == "Yes"
    assert ask("Are you authorised to work in Canada?")["answer"] == "No"
    assert ask("Will you require sponsorship to work in Canada?")["answer"] == "Yes"
    assert ask("Are you not willing to relocate?")["answer"] == ""
    assert ask("Do you have a CCNA?")["answer"] == ""
    assert ask("Do you hold the RHCSA?")["answer"] == "Yes"
    assert ask("How many years of experience do you have with Linux?")["answer"] == "", "no recorded years means no guess"
    assert ask("Do you have a disability?")["classification"] == "sensitive"
    assert ask("I certify that the information is true")["classification"] == "legal_declaration"
    assert ask("What is your favourite colour?")["classification"] == "unknown"


def test_preparation_builds_package_and_defaults_to_review(alex, job, queued):
    application = engine.prepare(engine.create_application(alex, job))
    assert application.state == "REVIEW_REQUIRED" and not queued
    assert "Automatic submission is disabled" in application.review_reasons
    assert {d.kind for d in application.documents.all()} == {"resume", "cover_letter"}
    assert application.resume_version.meta["job_version"] == job.version
    assert application.cover_letter.text.count("Infrastructure Engineer") >= 1


def test_ineligible_is_never_packaged(alex, org, queued):
    job = make_job(org, location="Remote - US")
    application = engine.prepare(engine.create_application(alex, job))
    assert application.state == "INELIGIBLE" and not application.documents.exists()
    with pytest.raises(engine.ApplicationError):
        engine.approve(application, None)


def test_limits_exclusions_and_kill_switches(alex, org, user):
    first = engine.prepare(engine.create_application(alex, make_job(org)))
    second = engine.prepare(engine.create_application(alex, make_job(org, title="Linux Engineer", location="Remote, worldwide")))
    assert hard_blocks(second) == []
    ApplicationPolicy.objects.filter(candidate=alex).update(max_per_day=0)
    assert "Daily application limit reached" in hard_blocks(second)
    ApplicationPolicy.objects.filter(candidate=alex).update(max_per_day=10)
    set_global_kill_switch(True)
    with pytest.raises(engine.ApplicationError, match="kill switch"):
        engine.approve(first, user)
    set_global_kill_switch(False)
    alex.preference.excluded_companies = ["Test Co Ltd"]
    alex.preference.save()
    with pytest.raises(engine.ApplicationError, match="exclusion"):
        engine.approve(first, user)


def test_automation_host_allow_list(settings):
    settings.AUTOMATION_ALLOWED_HOSTS = ["127.0.0.1:8765"]
    assert host_allowed("http://127.0.0.1:8765/a")
    assert not host_allowed("http://127.0.0.1:9999/a")
    assert not host_allowed("https://boards.greenhouse.io/x")
    assert not host_allowed("http://127.0.0.1:8765.evil.example/")


# ---------------- browser end-to-end against the local mock site ----------------
@pytest.fixture
def site(settings):
    server = mock_site.start()
    settings.AUTOMATION_ALLOWED_HOSTS = [f"127.0.0.1:{server.server_port}"]
    server.base = f"http://127.0.0.1:{server.server_port}"
    yield server
    server.shutdown()


@pytest.fixture
def ready(alex, org, user, site, queued):
    consent(alex)
    ApplicationPolicy.objects.filter(candidate=alex).update(
        mode="automatic", automatic_submission_enabled=True, dry_run=False, min_ats_score=60
    )

    def build(scenario, **kwargs):
        job = make_job(org, company=f"{scenario} Co", url=f"{site.base}/{scenario}", **kwargs)
        application = engine.prepare(engine.create_application(alex, job))
        assert application.state == "QUEUED", application.review_reasons
        return application

    return build


def run(application):
    engine.submit(application.pk)
    application.refresh_from_db()
    return application


@pytest.mark.browser
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("scenario", ["simple", "questions", "multistep", "exfiltrate", "redirect"])
def test_automatic_submission_is_confirmed(ready, site, user, scenario):
    application = run(ready(scenario))
    assert application.state == "AWAITING_RESPONSE", (application.review_reasons, application.attempts.first().log)
    assert application.confirmation_reference.startswith("MOCK-") and application.submitted_at
    assert len(site.submissions) == 1
    name, sent = site.submissions[0]["files"]["resume"]
    document = application.documents.get(kind="resume")
    import hashlib

    assert hashlib.sha256(sent).hexdigest() == document.sha256, "the exact stored resume was uploaded"
    assert engine.submit(application.pk).startswith("skipped"), "a redelivered task cannot submit twice"
    assert len(site.submissions) == 1
    user.attach_documents_to_email = True
    user.save()
    assert service.deliver_pending()["sent"] >= 1
    message = next(m for m in mail.outbox if m.subject.startswith("Successfully Applied"))
    assert application.confirmation_reference in message.body


@pytest.mark.browser
@pytest.mark.django_db(transaction=True)
def test_dynamic_fields_are_answered_from_facts(ready, site):
    application = run(ready("dynamic"))
    assert application.state == "AWAITING_RESPONSE", application.review_reasons
    assert site.submissions[0]["fields"]["relocate"] == "Yes" and site.submissions[0]["fields"]["notice"] == "4 weeks"


@pytest.mark.browser
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "scenario,reason",
    [
        ("unknown", "favourite server rack"),
        ("sensitive", "convicted"),
        ("captcha", "CAPTCHA"),
        ("login", "signing in"),
        ("mfa", "Multi-factor"),
    ],
)
def test_pauses_for_a_person(ready, site, scenario, reason):
    application = run(ready(scenario))
    assert application.state == "REVIEW_REQUIRED"
    assert reason in json.dumps(application.review_reasons)
    assert not site.submissions


@pytest.mark.browser
@pytest.mark.django_db(transaction=True)
def test_validation_error_is_a_failure(ready):
    application = run(ready("validation"))
    assert application.state == "SUBMISSION_FAILED" and "Phone number is invalid" in application.review_reasons[0]


@pytest.mark.browser
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("scenario", ["ambiguous", "network", "offsite"])
def test_unclear_outcomes_are_never_retried(ready, site, user, scenario):
    application = run(ready(scenario))
    assert application.state == "SUBMISSION_UNCERTAIN"
    assert engine.submit(application.pk).startswith("skipped")
    with pytest.raises(InvalidTransition):
        transition(application, "QUEUED", "test")
    assert len(site.submissions) == 1
    engine.reconcile(application, user, True, "Employer confirmed by phone")
    assert Application.objects.get(pk=application.pk).state == "AWAITING_RESPONSE"


@pytest.mark.browser
@pytest.mark.django_db(transaction=True)
def test_dry_run_and_kill_switch_send_nothing(ready, site, alex):
    application = ready("simple")
    ApplicationPolicy.objects.filter(candidate=alex).update(dry_run=True)
    assert run(application).state == "REVIEW_REQUIRED" and not site.submissions
    second = None
    ApplicationPolicy.objects.filter(candidate=alex).update(dry_run=False)
    second = ready("questions")
    alex.kill_switch = True
    alex.save()
    assert run(second).state == "REVIEW_REQUIRED" and not site.submissions


@pytest.mark.browser
@pytest.mark.django_db(transaction=True)
def test_kill_switch_pressed_while_form_is_open(ready, site, monkeypatch):
    from apps.applications.automation import GenericFormAdapter

    application = ready("simple")
    original = GenericFormAdapter._fill

    def fill_then_stop(self, page, plan, out):
        from apps.applications.automation import _off_loop

        _off_loop(set_global_kill_switch, True)
        return original(self, page, plan, out)

    monkeypatch.setattr(GenericFormAdapter, "_fill", fill_then_stop)
    assert run(application).state == "REVIEW_REQUIRED" and not site.submissions


def test_unauthorised_host_is_a_manual_handoff(alex, job, user, queued):
    application = engine.prepare(engine.create_application(alex, job))
    engine.approve(application, user)
    assert engine.submit(application.pk) == "handoff"
    application.refresh_from_db()
    assert application.state == "REVIEW_REQUIRED" and "Manual hand-off" in application.review_reasons[0]
    engine.record_manual_submission(application, user, "ABC123")
    assert application.state == "AWAITING_RESPONSE"


def test_stuck_submission_becomes_uncertain(alex, job):
    application = engine.create_application(alex, job)
    Application.objects.filter(pk=application.pk).update(state="SUBMITTING", updated_at="2020-01-01T00:00:00Z")
    assert engine.reconcile_stuck() == 1
    application.refresh_from_db()
    assert application.state == "SUBMISSION_UNCERTAIN"


# ---------------- notifications and recruiter mail ----------------
def test_outbox_deduplicates_retries_and_blocks_real_servers(user, settings, monkeypatch):
    first = service.enqueue(user, "x", "k", "s", "b")
    assert service.enqueue(user, "x", "k", "s", "b").pk == first.pk
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    settings.EMAIL_HOST = "smtp.gmail.com"
    assert service.deliver_pending() == {"sent": 0, "failed": 0, "held": 1}
    settings.EMAIL_HOST, settings.EMAIL_PORT = "127.0.0.1", 1
    assert service.deliver_pending()["failed"] == 1
    item = NotificationOutbox.objects.get()
    assert item.status == "pending" and item.attempts == 1 and item.next_attempt_at


@pytest.mark.parametrize(
    "subject,body,expected",
    [
        ("Your application", "We received your application.", "acknowledgement"),
        ("Update", "Unfortunately we will not be moving forward with your application.", "rejection"),
        ("Next step", "We would like to invite you to an interview next week.", "interview_invitation"),
        ("Good news", "We are pleased to offer you the position of Engineer.", "offer"),
        ("Task", "Please complete the online assessment on HackerRank.", "assessment"),
        ("Docs", "Please send us your reference documents.", "information_request"),
        ("Status", "Your application is under review.", "under_review"),
        ("Hi", "Just saying hello.", "general"),
    ],
)
def test_recruiter_classification(subject, body, expected):
    assert inbox.classify(subject, body)[0] == expected


def test_recruiter_mail_updates_only_when_certain(alex, org, user):
    consent(alex, "email_monitoring")
    job = make_job(org, company="Northstar Labs")
    application = engine.create_application(alex, job)
    Application.objects.filter(pk=application.pk).update(state="AWAITING_RESPONSE", submitted_at="2026-01-01T00:00:00Z")
    unclear = inbox.ingest(alex, "someone@mail.example", "Update", "Unfortunately we will not be moving forward.")
    assert unclear.needs_review and unclear.application is None
    offer = inbox.ingest(
        alex, "hr@northstarlabs.example", "Offer", "Northstar Labs: we are pleased to offer you the position of Infrastructure Engineer."
    )
    application.refresh_from_db()
    assert offer.needs_review and application.state == "AWAITING_RESPONSE", "offers always need a person"
    sure = inbox.ingest(
        alex,
        "hr@northstarlabs.example",
        "Infrastructure Engineer at Northstar Labs",
        "We would like to invite you to an interview.",
        "<m1>",
    )
    application.refresh_from_db()
    assert not sure.needs_review and application.state == "INTERVIEW_REQUESTED"
    assert inbox.ingest(alex, "x", "y", "z", "<m1>").pk == sure.pk
    inbox.confirm(offer, user, application)
    application.refresh_from_db()
    assert application.state == "OFFER_RECEIVED"
    alex.consents.all().delete()
    with pytest.raises(inbox.ConsentMissing):
        inbox.ingest(alex, "a", "b", "c")
