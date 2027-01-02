"""Hand one message to the candidate's own mail service. Every failure says whether it can have been sent."""

import base64
import smtplib
import ssl
from email.message import EmailMessage

import httpx
from django.conf import settings

from apps.accounts.services import decrypt
from apps.notifications import mailbox

LOCAL_HOSTS = {"localhost", "127.0.0.1", "mailpit", "development-mail"}


class NotSent(Exception):
    """The service did not take the message; sending again later cannot create a duplicate."""


class Unknown(Exception):
    """The service may have taken the message. It is never sent again automatically."""


def delivery_allowed(account) -> bool:
    """Real mail leaves only when the operator has switched it on; otherwise only a local development mailbox."""
    if settings.EMAIL_ALLOW_REAL:
        return True
    return account.kind == "smtp" and account.host in LOCAL_HOSTS | set(settings.MAIL_PRIVATE_HOSTS)


def _smtp(account, message: EmailMessage) -> str:
    if account.host not in LOCAL_HOSTS:
        try:
            mailbox.check_host(account.host)
        except mailbox.MailError as exc:
            raise NotSent(str(exc)) from exc
    password = decrypt(account.secret_encrypted) if account.secret_encrypted else ""
    context = ssl.create_default_context()
    try:
        if account.security == "ssl":
            connection: smtplib.SMTP = smtplib.SMTP_SSL(account.host, account.port, timeout=30, context=context)
        else:
            connection = smtplib.SMTP(account.host, account.port, timeout=30)
        if account.security == "starttls":
            connection.starttls(context=context)
        if account.username:
            connection.login(account.username, password)
    except (OSError, smtplib.SMTPException) as exc:
        raise NotSent(f"Could not sign in to the mail server ({type(exc).__name__})") from exc
    try:
        connection.send_message(message)
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError) as exc:
        raise NotSent(f"The mail server refused the message ({type(exc).__name__})") from exc
    except (OSError, smtplib.SMTPException) as exc:
        raise Unknown(f"The connection failed while sending ({type(exc).__name__})") from exc
    finally:
        try:
            connection.quit()
        except (OSError, smtplib.SMTPException):
            pass  # the message's fate was already decided above
    return "accepted by the SMTP server"


def _api(account, message: EmailMessage) -> str:
    try:
        token = mailbox._access_token(account)
    except (mailbox.MailError, httpx.HTTPError) as exc:
        raise NotSent(f"Could not sign in to the mail service: {exc}") from exc
    raw = message.as_bytes()
    headers = {"Authorization": f"Bearer {token}"}
    try:
        if account.kind == "gmail":
            response = httpx.post(
                "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                json={"raw": base64.urlsafe_b64encode(raw).decode()},
                headers=headers,
                timeout=60,
            )
        else:
            response = httpx.post(
                "https://graph.microsoft.com/v1.0/me/sendMail",
                content=base64.b64encode(raw),
                headers={**headers, "Content-Type": "text/plain"},
                timeout=60,
            )
    except httpx.ConnectError as exc:
        raise NotSent("The mail service could not be reached") from exc
    except httpx.HTTPError as exc:
        raise Unknown(f"The request failed while sending ({type(exc).__name__})") from exc
    if response.status_code >= 500:
        raise Unknown(f"The mail service returned HTTP {response.status_code}")
    if response.status_code not in (200, 202):
        raise NotSent(f"The mail service refused the message (HTTP {response.status_code})")
    return f"accepted by the {account.kind} service"


def send(account, message: EmailMessage) -> str:
    if not delivery_allowed(account):
        raise NotSent("Real email delivery is switched off on this server (EMAIL_ALLOW_REAL)")
    return _smtp(account, message) if account.kind == "smtp" else _api(account, message)
