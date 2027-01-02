"""Outgoing mail and mailbox monitoring: configure, connect, test."""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.mail import EmailMessage
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.services import encrypt
from apps.applications.models import SendingAccount
from apps.candidates.models import CandidateConsent, has_consent
from apps.core import audit
from apps.notifications import mailbox, smtp
from apps.notifications.inbox import ConsentMissing
from apps.notifications.models import MailAccount
from apps.notifications.service import delivery_allowed

from .common import candidates_for, get_candidate, rate_limited


def _save_smtp(request):
    if not request.user.is_staff:
        raise PermissionDenied("Only an operator can change outgoing mail")
    if request.POST.get("clear"):
        smtp.clear()
    else:
        host = request.POST.get("host", "").strip()
        if not host:
            raise ValueError("Enter the mail server name.")
        smtp.save(
            host,
            int(request.POST.get("port") or 0),
            request.POST.get("username", "").strip(),
            request.POST.get("password", ""),
            request.POST.get("security", "starttls"),
            request.POST.get("sender", "").strip() or settings.DEFAULT_FROM_EMAIL,
        )
    audit.record("email.smtp_saved", actor=request.user)


def _send_test(request):
    if rate_limited(f"mailtest:{request.user.pk}", 5):
        raise ValueError("Too many test messages; try again later.")
    if not delivery_allowed():
        raise ValueError("Real delivery is switched off (EMAIL_ALLOW_REAL). Only a local mail server can be used.")
    try:
        EmailMessage(
            "CareerPilot test message",
            "Outgoing mail is working.",
            smtp.effective()["sender"],
            [request.user.email],
            connection=smtp.connection(),
        ).send()
    except Exception as exc:
        raise ValueError(f"Sending failed: {type(exc).__name__}") from exc
    messages.success(request, f"The server accepted a test message for {request.user.email}.")


def _save_imap(request, candidate):
    host, username = request.POST.get("host", "").strip(), request.POST.get("username", "").strip()
    password = request.POST.get("password", "")
    if not (host and username and password):
        raise ValueError("Server, user name and password are all required.")
    port = int(request.POST.get("port") or 993)
    use_ssl = not (host in settings.MAIL_PRIVATE_HOSTS and port != 993)
    account, _ = MailAccount.objects.update_or_create(
        candidate=candidate,
        kind="imap",
        defaults={"host": host, "port": port, "username": username, "secret_encrypted": encrypt(password), "use_ssl": use_ssl},
    )
    mailbox.sync(account)  # proves the settings work
    messages.success(request, f"Connected. {account.last_counts['kept']} messages about applications were found.")


@login_required
def email_settings(request):
    candidates = candidates_for(request)
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "smtp":
                _save_smtp(request)
            elif action == "test":
                _send_test(request)
            else:
                candidate = get_candidate(request, request.POST.get("candidate"))
                if not has_consent(candidate, CandidateConsent.Kind.EMAIL_MONITORING):  # type: ignore[arg-type]
                    raise ConsentMissing("Record this candidate's consent to email monitoring first (on their profile).")
                if action == "imap":
                    _save_imap(request, candidate)
                elif action in mailbox.OAUTH and not action.endswith("_send"):
                    state, verifier = mailbox.new_state()
                    url = mailbox.authorization_url(action, state, verifier)
                    request.session["mail_oauth"] = {"state": state, "verifier": verifier, "candidate": str(candidate.pk), "kind": action}
                    return redirect(url)
        except (ValueError, ConsentMissing, mailbox.MailError) as exc:
            messages.error(request, str(exc))
        return redirect("email_settings")
    return render(
        request,
        "web/email_settings.html",
        {
            "smtp": smtp.effective(),
            "delivery_allowed": delivery_allowed(),
            "candidates": candidates,
            "accounts": MailAccount.objects.filter(candidate__in=candidates).select_related("candidate"),
            "oauth": [
                (k, v["label"], bool(mailbox.client_credentials(k)[0]), v["env"])
                for k, v in mailbox.OAUTH.items()
                if not k.endswith("_send")
            ],
            "sending": SendingAccount.objects.filter(candidate__in=candidates).select_related("candidate"),
            "send_providers": [
                (k, v["label"], bool(mailbox.client_credentials(k)[0])) for k, v in mailbox.OAUTH.items() if k.endswith("_send")
            ],
        },
    )


@login_required
def email_oauth_callback(request, kind):
    pending = request.session.pop("mail_oauth", None)
    state = request.GET.get("state", "")
    if not pending or pending["kind"] != kind or not state or state != pending["state"]:
        raise PermissionDenied("This sign-in was not started here")
    candidate = get_object_or_404(candidates_for(request, write=True), pk=pending["candidate"])
    if request.GET.get("error") or not request.GET.get("code"):
        messages.error(request, "The mail provider did not grant access.")
        return redirect("email_settings")
    try:
        token = mailbox.exchange_code(kind, request.GET["code"], pending["verifier"])
        if kind.endswith("_send"):
            values = {"kind": kind.removesuffix("_send"), "address": candidate.email, "secret_encrypted": encrypt(token)}
            SendingAccount.objects.update_or_create(candidate=candidate, defaults=values)
            audit.record("email.sending_connected", actor=request.user, target=candidate, provider=values["kind"])
            messages.success(request, "Connected for sending. Nothing has been sent.")
            return redirect("email_settings")
        MailAccount.objects.update_or_create(candidate=candidate, kind=kind, defaults={"secret_encrypted": encrypt(token)})
        audit.record("email.mailbox_connected", actor=request.user, target=candidate, provider=kind)
        messages.success(request, "Connected. Messages are checked every 15 minutes, or use Check now.")
    except mailbox.MailError as exc:
        messages.error(request, str(exc))
    return redirect("email_settings")


@login_required
@require_POST
def mailbox_action(request, pk):
    account = get_object_or_404(MailAccount.objects.filter(candidate__in=candidates_for(request)), pk=pk)
    get_candidate(request, account.candidate_id)
    if request.POST.get("action") == "disconnect":
        account.delete()
        messages.success(request, "Disconnected and the stored credential deleted. You can also revoke access at the provider.")
    else:
        try:
            counts = mailbox.sync(account)
            messages.success(request, f"Read {counts['read']} messages; kept {counts['kept']} about applications.")
        except (ConsentMissing, mailbox.MailError) as exc:
            messages.error(request, str(exc))
    return redirect("email_settings")
