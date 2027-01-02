"""Applications by email, sent to a development mailbox on localhost. Nothing leaves the machine."""

from email import policy as email_policy
from email.parser import BytesParser

import pytest

from apps.applications import email_application, engine
from apps.applications.email_instructions import domain_check, instructions, subject_for
from apps.applications.models import SendingAccount
from apps.applications.policy import policy_for, set_global_kill_switch
from apps.candidates.models import CandidateConsent
from apps.jobs import ingest
from apps.jobs.raw import RawJob
from apps.notifications import inbox
from tests.smtp_server import Mailbox

pytestmark = pytest.mark.django_db

ADVERT = """We need a Linux Support Engineer to support Linux servers and write Bash scripts.
Requirements
- Linux
- Bash
How to apply
Send your resume and cover letter in PDF format to careers@acmehosting.com.
The subject line should read "Linux Support Engineer - [Your Name]". Reference number: LSE-2027-04
Questions about our services go to sales@acmehosting.com."""


def vacancy(candidate, body=ADVERT, number="1", company="Acme Hosting"):
    raw = RawJob(number, "Linux Support Engineer", company, "Remote - Worldwide", body, f"https://jobs.acmehosting.com/{number}")
    return ingest.upsert(candidate.organization, raw)[0]


@pytest.fixture
def ready(candidates, user):
    candidate = candidates[0]
    candidate.organization.jobs.all().delete()
    policy = policy_for(candidate)
    policy.dry_run = False
    policy.save()
    CandidateConsent.objects.create(candidate=candidate, kind="send_email", granted_by=user)
    CandidateConsent.objects.create(candidate=candidate, kind="email_monitoring", granted_by=user)
    return candidate


def prepared(candidate, user, mailbox, job=None):
    SendingAccount.objects.update_or_create(
        candidate=candidate,
        defaults={"kind": "smtp", "address": "alex@example.com", "host": "127.0.0.1", "port": mailbox.port, "security": "none"},
    )
    application = engine.create_application(candidate, job or vacancy(candidate), user)
    engine.prepare(application, user)
    application.refresh_from_db()
    return application


def approve_and_submit(application, user):
    engine.approve(application, user)
    result = engine.submit(application.pk)
    application.refresh_from_db()
    return result


def test_instructions_are_read_from_the_posting(ready):
    found = instructions(vacancy(ready))
    assert found["recipient"] == "careers@acmehosting.com"
    assert found["reference"] == "LSE-2027-04" and found["formats"] == ["pdf"]
    assert found["attachments"] == ["resume", "cover_letter"]
    assert subject_for(found, vacancy(ready), ready) == f"Linux Support Engineer - {ready.full_name}"
    assert instructions(vacancy(ready, "Contact sales@acmehosting.com about our hosting.", "2", "Other Hosting")) is None
    assert instructions(vacancy(ready, "Send your CV to noreply@acmehosting.com", "3", "Third Hosting")) is None


def test_recipient_must_plausibly_be_the_employer(ready):
    job = vacancy(ready)
    assert domain_check("careers@acmehosting.com", job)[0]
    assert not domain_check("acme.jobs@gmail.com", job)[0]
    assert not domain_check("hr@unrelated-collector.net", job)[0]


def test_an_approved_application_is_sent_once_and_only_confirmed_by_the_employer(ready, user):
    with Mailbox() as mailbox:
        application = prepared(ready, user, mailbox)
        assert application.state == "REVIEW_REQUIRED" and not mailbox.messages
        assert approve_and_submit(application, user) == "sent"
        assert engine.submit(application.pk) == "skipped: EMAIL_SENT"
    assert len(mailbox.messages) == 1
    message = BytesParser(policy=email_policy.default).parsebytes(mailbox.messages[0])
    assert message["To"] == "careers@acmehosting.com"
    names = [part.get_filename() for part in message.iter_attachments()]
    assert len(names) == 2 and all(n.endswith(".pdf") for n in names)
    record = application.emails.get()
    assert record.status == "accepted" and record.message_id == message["Message-ID"]
    assert application.state == "EMAIL_SENT" and application.confirmation_reference == ""

    inbox.ingest(
        ready,
        "careers@acmehosting.com",
        "Application received",
        "Thank you for your application for Linux Support Engineer at Acme Hosting.",
    )
    application.refresh_from_db()
    assert application.state == "AWAITING_RESPONSE" and application.emails.get().status == "acknowledged"


def test_a_bounce_fails_the_application(ready, user):
    with Mailbox() as mailbox:
        application = prepared(ready, user, mailbox)
        approve_and_submit(application, user)
    message_id = application.emails.get().message_id
    bounce = (
        "From: mailer-daemon@example.com\r\nSubject: Undelivered\r\n"
        'Content-Type: multipart/report; report-type=delivery-status; boundary="b"\r\n\r\n'
        "--b\r\nContent-Type: message/delivery-status\r\n\r\nReporting-MTA: dns; example.com\r\n\r\n"
        "Final-Recipient: rfc822; careers@acmehosting.com\r\nAction: failed\r\nStatus: 5.1.1\r\n\r\n"
        f"--b\r\nContent-Type: message/rfc822\r\n\r\nMessage-ID: {message_id}\r\n\r\nx\r\n--b--\r\n"
    ).encode()
    assert email_application.delivery_report(ready, bounce).status == "bounced"
    application.refresh_from_db()
    assert application.state == "SUBMISSION_FAILED"


@pytest.mark.parametrize(
    ("behaviour", "result", "state"), [("recipient", "failed", "SUBMISSION_FAILED"), ("drop", "uncertain", "SUBMISSION_UNCERTAIN")]
)
def test_refusal_and_lost_connection_are_told_apart(ready, user, behaviour, result, state):
    with Mailbox(reject=behaviour) as mailbox:
        application = prepared(ready, user, mailbox)
        assert approve_and_submit(application, user) == result
        assert engine.submit(application.pk) == f"skipped: {state}"
    assert application.state == state
    assert len(mailbox.messages) == (1 if behaviour == "drop" else 0)


@pytest.mark.parametrize("stop", ["consent", "kill", "expired", "dry_run"])
def test_nothing_is_sent_when_withdrawn_suspended_expired_or_dry(ready, user, stop):
    with Mailbox() as mailbox:
        application = prepared(ready, user, mailbox)
        engine.approve(application, user)
        if stop == "consent":
            ready.consents.filter(kind="send_email").delete()
        elif stop == "kill":
            set_global_kill_switch(True)
        elif stop == "expired":
            application.job.status = "expired"
            application.job.save()
        else:
            policy = policy_for(ready)
            policy.dry_run = True
            policy.save()
        engine.submit(application.pk)
    application.refresh_from_db()
    assert mailbox.messages == [] and application.state == "REVIEW_REQUIRED"


def test_a_missing_required_attachment_blocks_sending(ready, user):
    body = ADVERT.replace("resume and cover letter", "resume, cover letter and copies of certificates")
    with Mailbox() as mailbox:
        application = prepared(ready, user, mailbox, vacancy(ready, body))
        assert approve_and_submit(application, user) == "blocked"
    assert mailbox.messages == []
    assert "Required attachment missing: copies of certificates" in application.review_reasons


def test_real_delivery_is_refused_unless_switched_on(ready, user):
    with Mailbox() as mailbox:
        application = prepared(ready, user, mailbox)
        SendingAccount.objects.filter(candidate=ready).update(host="smtp.example.com")
        assert approve_and_submit(application, user) == "failed"
    assert "switched off" in application.review_reasons[0]


def test_preview_and_attachments_on_screen(ready, user, client):
    client.force_login(user)
    with Mailbox() as mailbox:
        application = prepared(ready, user, mailbox)
    page = client.get(f"/applications/{application.pk}/").content.decode()
    assert "careers@acmehosting.com" in page and "matches the site" in page
    upload = client.post(f"/candidates/{ready.pk}/documents/", {"kind": "certificates", "file": _pdf()})
    assert upload.status_code == 302
    document = ready.supporting_documents.get()
    client.post(f"/applications/{application.pk}/attachments/", {"document": document.pk})
    assert application.documents.filter(kind="certificates").exists()
    assert client.get("/settings/email/").status_code == 200


def _pdf():
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile("certs.pdf", b"%PDF-1.4 synthetic", content_type="application/pdf")
