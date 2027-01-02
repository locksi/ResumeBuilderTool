"""Email applications: the candidate's sending account and the documents they may attach."""

import io

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.services import encrypt
from apps.api.extension import issue_token
from apps.applications.models import ApplicationDocument, SendingAccount, SupportingDocument
from apps.core import audit
from apps.core.storage import read_private, save_private
from apps.notifications import mailbox

from .common import candidates_for, get_candidate

MAGIC = {"pdf": b"%PDF-", "png": b"\x89PNG", "jpg": b"\xff\xd8\xff", "docx": b"PK\x03\x04"}
EDITABLE_STATES = {"PACKAGE_READY", "REVIEW_REQUIRED"}


def connect_smtp(request, candidate) -> None:
    host = request.POST.get("host", "").strip()
    address = request.POST.get("address", "").strip()
    username = request.POST.get("username", "").strip()
    password = request.POST.get("password", "")
    security = request.POST.get("security", "starttls")
    port = int(request.POST.get("port") or 587)
    if not host or "@" not in address or not 0 < port < 65536 or security not in ("starttls", "ssl", "none"):
        raise ValueError("Enter the server, port, security and your email address.")
    if username and security == "none":
        raise ValueError("A password would be sent unencrypted; choose STARTTLS or SSL.")
    values = {"kind": "smtp", "address": address, "host": host, "port": port, "security": security, "username": username}
    values["secret_encrypted"] = encrypt(password) if password else ""
    SendingAccount.objects.update_or_create(candidate=candidate, defaults=values)
    audit.record("email.sending_connected", actor=request.user, target=candidate, provider="smtp")


@login_required
@require_POST
def sending_account(request):
    candidate = get_candidate(request, request.POST.get("candidate"))
    action = request.POST.get("action")
    try:
        if action == "disconnect":
            SendingAccount.objects.filter(candidate=candidate).delete()
            audit.record("email.sending_disconnected", actor=request.user, target=candidate)
        elif action == "smtp":
            connect_smtp(request, candidate)
            messages.success(request, "Saved. Nothing has been sent.")
        elif action in ("gmail_send", "microsoft_send"):
            state, verifier = mailbox.new_state()
            url = mailbox.authorization_url(action, state, verifier)
            request.session["mail_oauth"] = {"state": state, "verifier": verifier, "candidate": str(candidate.pk), "kind": action}
            return redirect(url)
    except (ValueError, mailbox.MailError) as exc:
        messages.error(request, str(exc))
    return redirect("email_settings")


@login_required
@require_POST
def supporting_upload(request, pk):
    candidate = get_candidate(request, pk)
    upload = request.FILES.get("file")
    kind = request.POST.get("kind")
    data = upload.read(5 * 1024 * 1024 + 1) if upload else b""
    extension = next((ext for ext, magic in MAGIC.items() if data.startswith(magic)), "")
    if kind not in dict(SupportingDocument._meta.get_field("kind").choices) or not extension or len(data) > 5 * 1024 * 1024:
        messages.error(request, "Attach a PDF, Word, PNG or JPEG file of at most 5 MB.")
    else:
        if extension == "docx":
            from apps.documents.files import FileRejected, validate_upload

            try:
                validate_upload(upload.name, io.BytesIO(data).getvalue())
            except FileRejected as exc:
                messages.error(request, str(exc))
                return redirect("candidate", pk)
        path, digest = save_private(f"supporting/{candidate.pk}", extension, data)
        name = "".join(c for c in (upload.name or kind) if c.isalnum() or c in " ._-")[:150] or f"{kind}.{extension}"
        SupportingDocument.objects.create(candidate=candidate, kind=kind, filename=name, path=path, sha256=digest)
        messages.success(request, "Saved. It is attached to an application only when you add it there.")
    return redirect("candidate", pk)


@login_required
@require_POST
def application_attachment(request, pk):
    """Add or remove one of the candidate's supporting documents on one application."""
    from apps.applications.models import Application

    application = get_object_or_404(Application.objects.filter(candidate__in=candidates_for(request)), pk=pk)
    get_candidate(request, application.candidate_id)
    if application.state not in EDITABLE_STATES:
        raise PermissionDenied("Attachments can only change while the application is awaiting review")
    if request.POST.get("remove"):
        kinds = dict(SupportingDocument._meta.get_field("kind").choices)
        ApplicationDocument.objects.filter(application=application, pk=request.POST["remove"], kind__in=kinds).delete()
    else:
        chosen = get_object_or_404(application.candidate.supporting_documents, pk=request.POST.get("document"))
        path, digest = save_private(f"applications/{application.pk}", chosen.filename.rsplit(".", 1)[-1], read_private(chosen.path))
        application.documents.filter(kind=chosen.kind).delete()
        ApplicationDocument.objects.create(application=application, kind=chosen.kind, filename=chosen.filename, path=path, sha256=digest)
    return redirect("application", pk)


@login_required
def extension_access(request):
    """Create and revoke the tokens the browser extension signs in with."""
    token = ""
    if request.method == "POST":
        if revoke := request.POST.get("revoke"):
            request.user.extension_tokens.filter(pk=revoke, revoked_at__isnull=True).update(revoked_at=timezone.now())
            audit.record("extension.token_revoked", actor=request.user)
            return redirect("extension_access")
        token = issue_token(request.user, request.POST.get("name", ""))
    response = render(request, "web/extension.html", {"token": token, "tokens": request.user.extension_tokens.all()})
    response["Cache-Control"] = "no-store"
    return response
