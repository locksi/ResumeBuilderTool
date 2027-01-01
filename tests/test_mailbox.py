"""Mailbox monitoring, OAuth, outgoing mail settings and follow-ups.

The IMAP and SMTP round trip runs only when a local GreenMail server is listening (ports 3025/3143).
"""

import base64
import datetime as dt
import socket
import uuid
from email.message import EmailMessage
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from django.core import mail
from django.utils import timezone

from apps.accounts.services import encrypt
from apps.applications import engine
from apps.applications.models import Application
from apps.core.models import SystemSetting
from apps.notifications import mailbox, service, smtp
from apps.notifications.models import MailAccount, NotificationOutbox
from tests.conftest import consent, make_job


def local_mail_server() -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.3)
        return probe.connect_ex(("127.0.0.1", 3143)) == 0


def message(subject, body, sender="hr@testco.example", to="me@test.local") -> EmailMessage:
    item = EmailMessage()
    item["From"], item["To"], item["Subject"], item["Message-ID"] = sender, to, subject, f"<{uuid.uuid4()}@test>"
    item.set_content(body)
    return item


def submitted(alex, org) -> Application:
    application = engine.create_application(alex, make_job(org))
    Application.objects.filter(pk=application.pk).update(state="AWAITING_RESPONSE", submitted_at=timezone.now() - dt.timedelta(days=30))
    application.refresh_from_db()
    return application


@pytest.mark.django_db
@pytest.mark.skipif(not local_mail_server(), reason="no local GreenMail server")
def test_imap_and_smtp_round_trip_with_a_real_server(alex, org, user, settings):
    import smtplib

    consent(alex, "email_monitoring")
    settings.MAIL_PRIVATE_HOSTS = ["127.0.0.1"]
    settings.EMAIL_HOST = "127.0.0.1"
    application = submitted(alex, org)
    inbox = f"{uuid.uuid4().hex[:8]}@test.local"
    with smtplib.SMTP("127.0.0.1", 3025) as server:
        server.send_message(
            message("Interview", "We would like to invite you to an interview for the Infrastructure Engineer role at Test Co.", to=inbox)
        )
        server.send_message(message("Dinner", "Are you free on Friday?", sender="friend@example.org", to=inbox))
    account = MailAccount.objects.create(
        candidate=alex, kind="imap", host="127.0.0.1", port=3143, use_ssl=False, username=inbox, secret_encrypted=encrypt("x")
    )
    assert mailbox.sync(account) == {"read": 2, "kept": 1, "ignored": 1}
    assert mailbox.sync(account)["kept"] == 0
    application.refresh_from_db()
    assert application.state == "INTERVIEW_REQUESTED"
    assert not alex.recruiter_messages.filter(subject="Dinner").exists()

    smtp.save("127.0.0.1", 3025, "", "", "none", "careerpilot@test.local")
    item = service.enqueue(user, "test", "roundtrip", "Hello from the outbox", "body")
    assert service.deliver_pending()["sent"] >= 1
    item.refresh_from_db()
    assert item.status == "sent"


def fake_api(monkeypatch, raw: bytes):
    monkeypatch.setattr(
        mailbox.httpx, "post", lambda url, **kw: httpx.Response(200, json={"access_token": "a", "refresh_token": "rotated"})
    )

    def get(url, params=None, headers=None, timeout=None):
        assert headers["Authorization"] == "Bearer a"
        if url.endswith("/$value"):
            return httpx.Response(200, content=raw)
        if url.endswith("/messages/m1"):
            return httpx.Response(200, json={"raw": base64.urlsafe_b64encode(raw).decode().rstrip("=")})
        if "gmail" in url:
            return httpx.Response(200, json={"messages": [{"id": "m1"}]})
        return httpx.Response(200, json={"value": [{"id": "g1"}]})

    monkeypatch.setattr(mailbox.httpx, "get", get)


@pytest.mark.django_db
@pytest.mark.parametrize("kind", ["gmail", "microsoft"])
def test_gmail_and_graph_messages_are_read(alex, org, monkeypatch, kind):
    consent(alex, "email_monitoring")
    submitted(alex, org)
    fake_api(monkeypatch, bytes(message("Your application", "Unfortunately we will not be moving forward. Test Co")))
    account = MailAccount.objects.create(candidate=alex, kind=kind, secret_encrypted=encrypt("refresh"))
    assert mailbox.sync(account)["kept"] == 1
    assert alex.recruiter_messages.get().classification == "rejection"
    account.refresh_from_db()
    assert mailbox.decrypt(account.secret_encrypted) == "rotated"


@pytest.mark.django_db
def test_oauth_flow_checks_state_and_stores_only_the_encrypted_refresh_token(alex, user, client_for, monkeypatch):
    consent(alex, "email_monitoring")
    client = client_for(user)
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    client.post("/settings/email/", {"action": "gmail", "candidate": alex.pk})
    assert not MailAccount.objects.exists()
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "cs")
    response = client.post("/settings/email/", {"action": "gmail", "candidate": alex.pk})
    query = parse_qs(urlparse(response.url).query)
    assert query["scope"] == ["https://www.googleapis.com/auth/gmail.readonly"] and query["code_challenge_method"] == ["S256"]
    assert client.get("/settings/email/oauth/gmail/callback/?state=forged&code=c").status_code == 403
    response = client.post("/settings/email/", {"action": "gmail", "candidate": alex.pk})
    state = parse_qs(urlparse(response.url).query)["state"][0]
    monkeypatch.setattr(mailbox.httpx, "post", lambda url, **kw: httpx.Response(200, json={"refresh_token": "r-1"}))
    client.get(f"/settings/email/oauth/gmail/callback/?state={state}&code=c")
    account = MailAccount.objects.get()
    assert account.secret_encrypted != "r-1" and mailbox.decrypt(account.secret_encrypted) == "r-1"
    assert client.get(f"/settings/email/oauth/gmail/callback/?state={state}&code=c").status_code == 403  # single use


@pytest.mark.django_db
def test_mailbox_host_must_be_public(settings):
    settings.MAIL_PRIVATE_HOSTS = []
    for host in ("127.0.0.1", "localhost", "169.254.169.254", "10.0.0.8"):
        with pytest.raises(mailbox.MailError):
            mailbox.check_host(host)


@pytest.mark.django_db
def test_smtp_settings_are_operator_only_and_guard_real_delivery(user, client_for, settings):
    client = client_for(user)
    data = {"action": "smtp", "host": "smtp.example.com", "port": 587, "security": "starttls", "username": "u", "password": "p"}
    assert client.post("/settings/email/", data).status_code == 403
    user.is_staff = True
    user.save()
    client.post("/settings/email/", data)
    stored = SystemSetting.objects.get(key="smtp").value
    assert stored["password"] != "p" and not service.delivery_allowed()
    settings.EMAIL_ALLOW_REAL = True
    assert service.delivery_allowed()
    assert smtp.connection().password == "p"
    with pytest.raises(ValueError):
        smtp.save("h", 25, "u", "p", "none", "a@b.co")
    assert "Send me a test message" in client.get("/settings/email/").content.decode()


@pytest.mark.django_db
def test_follow_up_is_sent_once(alex, org):
    submitted(alex, org)
    assert service.follow_up_reminders() >= 1
    assert service.follow_up_reminders() == 0
    assert NotificationOutbox.objects.filter(kind="follow_up").exists()
    assert not mail.outbox
