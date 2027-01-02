"""Read-only monitoring of a candidate's own mailbox: IMAP, Gmail (OAuth) or Microsoft 365 / Outlook (Graph).

Only messages that look like replies about applications are kept. Nothing is sent, moved or marked as read.
"""

import base64
import datetime as dt
import hashlib
import imaplib
import ipaddress
import logging
import os
import re
import secrets
import socket
import ssl
from typing import Any
from urllib.parse import quote, urlencode

import httpx
from django.conf import settings
from django.utils import timezone

from apps.accounts.services import decrypt, encrypt
from apps.applications import email_application
from apps.candidates.models import CandidateConsent, has_consent

from . import inbox
from .models import MailAccount

log = logging.getLogger(__name__)
FETCH_LIMIT = 50
FIRST_SYNC_DAYS = 30
ABOUT_APPLICATIONS = re.compile(r"\b(application|applying|applied|position|role|vacancy|interview|candidacy|recruit)", re.I)


class MailError(RuntimeError):
    pass


# --- OAuth ------------------------------------------------------------------------------------------------------

OAUTH: dict[str, dict[str, Any]] = {
    "gmail": {
        "label": "Gmail",
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scope": "https://www.googleapis.com/auth/gmail.readonly",
        "extra": {"access_type": "offline", "prompt": "consent"},
        "env": ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"),
    },
    "microsoft": {
        "label": "Microsoft 365 / Outlook",
        "authorize": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "token": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "scope": "offline_access https://graph.microsoft.com/Mail.Read",
        "extra": {},
        "env": ("MS_CLIENT_ID", "MS_CLIENT_SECRET"),
    },
}


# Sending is a separate authorisation with its own narrow scope.
SEND_SCOPES = {"gmail": "https://www.googleapis.com/auth/gmail.send", "microsoft": "offline_access https://graph.microsoft.com/Mail.Send"}
for _kind, _scope in SEND_SCOPES.items():
    OAUTH[f"{_kind}_send"] = {**OAUTH[_kind], "scope": _scope, "label": f"{OAUTH[_kind]['label']} (sending)"}


def client_credentials(kind: str) -> tuple[str, str]:
    first, second = OAUTH[kind]["env"]
    return os.environ.get(first, ""), os.environ.get(second, "")


def redirect_uri(kind: str) -> str:
    return f"{settings.SITE_URL}/settings/email/oauth/{kind}/callback/"


def authorization_url(kind: str, state: str, verifier: str) -> str:
    provider, (client_id, _) = OAUTH[kind], client_credentials(kind)
    if not client_id:
        raise MailError(f"{provider['label']} is not set up on this server: {' and '.join(provider['env'])} are needed")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    query = {
        "client_id": client_id,
        "redirect_uri": redirect_uri(kind),
        "response_type": "code",
        "scope": provider["scope"],
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        **provider["extra"],
    }
    return f"{provider['authorize']}?{urlencode(query)}"


def new_state() -> tuple[str, str]:
    return secrets.token_urlsafe(24), secrets.token_urlsafe(48)


def _token_request(kind: str, data: dict) -> dict:
    client_id, client_secret = client_credentials(kind)
    response = httpx.post(OAUTH[kind]["token"], data={**data, "client_id": client_id, "client_secret": client_secret}, timeout=30)
    if response.status_code != 200:
        # The body can echo request values, so only the provider's error code is reported.
        code = response.json().get("error", "") if "json" in response.headers.get("content-type", "") else ""
        raise MailError(f"{OAUTH[kind]['label']} refused the request ({response.status_code} {str(code)[:60]})")
    return response.json()


def exchange_code(kind: str, code: str, verifier: str) -> str:
    data = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(kind), "code_verifier": verifier}
    refresh = _token_request(kind, data).get("refresh_token")
    if not refresh:
        raise MailError("No refresh token was returned; remove the app's access at the provider and connect again")
    return refresh


def _access_token(account: MailAccount) -> str:
    result = _token_request(account.kind, {"grant_type": "refresh_token", "refresh_token": decrypt(account.secret_encrypted)})
    if result.get("refresh_token"):  # Microsoft rotates them
        account.secret_encrypted = encrypt(result["refresh_token"])
        account.save(update_fields=["secret_encrypted", "updated_at"])
    return result["access_token"]


def _api_get(url: str, token: str, **params) -> httpx.Response:
    response = httpx.get(url, params=params or None, headers={"Authorization": f"Bearer {token}"}, timeout=30)
    if response.status_code != 200:
        raise MailError(f"The mail service returned HTTP {response.status_code}")
    return response


def fetch_gmail(account: MailAccount, since: dt.datetime) -> list[bytes]:
    token = _access_token(account)
    base = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
    listing = _api_get(base, token, q=f"after:{int(since.timestamp())} in:inbox", maxResults=FETCH_LIMIT).json()
    messages = []
    for item in listing.get("messages", []):
        raw = _api_get(f"{base}/{quote(item['id'], safe='')}", token, format="raw").json()["raw"]
        messages.append(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
    return messages


def fetch_microsoft(account: MailAccount, since: dt.datetime) -> list[bytes]:
    token = _access_token(account)
    base = "https://graph.microsoft.com/v1.0/me"
    listing = _api_get(
        f"{base}/mailFolders/inbox/messages",
        token,
        **{"$filter": f"receivedDateTime ge {since:%Y-%m-%dT%H:%M:%SZ}", "$top": FETCH_LIMIT, "$select": "id"},
    ).json()
    return [_api_get(f"{base}/messages/{quote(item['id'], safe='')}/$value", token).content for item in listing.get("value", [])]


# --- IMAP -------------------------------------------------------------------------------------------------------


def check_host(host: str) -> None:
    """A mailbox address is user input: it must not reach services inside the deployment."""
    if host in settings.MAIL_PRIVATE_HOSTS:
        return
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise MailError("The mail server name could not be resolved") from exc
    if not all(ipaddress.ip_address(info[4][0]).is_global for info in infos):
        raise MailError("That mail server address is not a public one")


def fetch_imap(account: MailAccount, since: dt.datetime) -> list[bytes]:
    check_host(account.host)
    connection: imaplib.IMAP4
    try:
        if account.use_ssl:
            connection = imaplib.IMAP4_SSL(account.host, account.port, ssl_context=ssl.create_default_context(), timeout=30)
        elif account.host in settings.MAIL_PRIVATE_HOSTS:
            connection = imaplib.IMAP4(account.host, account.port, timeout=30)  # local test server only
        else:
            raise MailError("Unencrypted IMAP is not allowed")
        with connection:
            connection.login(account.username, decrypt(account.secret_encrypted))
            status, _ = connection.select("INBOX", readonly=True)
            if status != "OK":
                raise MailError("The inbox could not be opened")
            # IMAP dates are English month names regardless of locale.
            month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[since.month - 1]
            _, found = connection.search(None, "SINCE", f"{since.day:02d}-{month}-{since.year}")
            messages = []
            for number in found[0].split()[-FETCH_LIMIT:]:
                _, data = connection.fetch(number, "(BODY.PEEK[]<0.500000>)")
                messages += [part[1] for part in data if isinstance(part, tuple)]
            return messages
    except (imaplib.IMAP4.error, OSError) as exc:
        raise MailError(f"IMAP failed: {type(exc).__name__}") from exc


FETCHERS = {"imap": fetch_imap, "gmail": fetch_gmail, "microsoft": fetch_microsoft}


def relevant(candidate, message: dict) -> bool:
    application, _ = inbox.associate(candidate, message["sender"], message["subject"], message["body"])
    if application:
        return True
    kind, _ = inbox.classify(message["subject"], message["body"])
    return kind != "general" and bool(ABOUT_APPLICATIONS.search(f"{message['subject']}\n{message['body']}"))


def sync(account: MailAccount) -> dict:
    if not has_consent(account.candidate, CandidateConsent.Kind.EMAIL_MONITORING):  # type: ignore[arg-type]
        raise inbox.ConsentMissing("The candidate has not consented to recruiter email analysis")
    started = timezone.now()
    # A day of overlap covers date-only search and clock differences; duplicates are dropped by message ID.
    since = (account.last_sync_at or started - dt.timedelta(days=FIRST_SYNC_DAYS)) - dt.timedelta(days=1)
    try:
        raws = FETCHERS[account.kind](account, since)
    except (MailError, httpx.HTTPError, KeyError, ValueError) as exc:
        account.last_error = str(exc)[:200] or type(exc).__name__
        account.save(update_fields=["last_error", "updated_at"])
        raise MailError(account.last_error) from exc
    counts = {"read": len(raws), "kept": 0, "ignored": 0}
    for raw in raws:
        try:
            if email_application.delivery_report(account.candidate, raw):
                counts["kept"] += 1
                continue
            message = inbox.parse_eml(raw)
            if not relevant(account.candidate, message):
                counts["ignored"] += 1
                continue
            before = account.candidate.recruiter_messages.count()
            inbox.ingest(account.candidate, **message)
            counts["kept"] += account.candidate.recruiter_messages.count() - before
        except Exception:
            log.exception("a mailbox message could not be processed")
    account.last_sync_at, account.last_error, account.last_counts = started, "", counts
    account.save(update_fields=["last_sync_at", "last_error", "last_counts", "updated_at"])
    return counts
