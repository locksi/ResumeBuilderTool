"""Applications sent by email to the address a vacancy publishes for them. Separate from notifications."""

from email import policy as email_policy
from email.message import EmailMessage, Message
from email.parser import BytesParser
from email.utils import formataddr, make_msgid
from typing import cast

from apps.candidates.models import CandidateConsent, has_consent
from apps.core.storage import read_private
from apps.resumes.services import export_version

from . import cover_letters
from .email_instructions import LABELS, domain_check, instructions, subject_for
from .models import EmailApplication, SendingAccount
from .states import transition

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
TYPES = {
    "pdf": ("application", "pdf"),
    "docx": ("application", "vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "png": ("image", "png"),
    "jpg": ("image", "jpeg"),
}


def account_for(candidate) -> SendingAccount | None:
    return SendingAccount.objects.filter(candidate=candidate).first()


def _attachments(application, found: dict) -> list[tuple[str, str, bytes]]:
    """(kind, filename, content) for every document on the application, in the format the posting asks for."""
    want_word = found["formats"] == ["docx"]
    out = []
    for document in application.documents.all().order_by("kind"):
        name, data = document.filename, read_private(document.path)
        if want_word and document.kind == "resume" and application.resume_version:
            export = export_version(application.resume_version, "docx")
            name, data = name.rsplit(".", 1)[0] + ".docx", read_private(export.path)
        elif want_word and document.kind == "cover_letter" and application.cover_letter:
            name, data = name.rsplit(".", 1)[0] + ".docx", cover_letters.render(application.cover_letter, "docx")
        out.append((document.kind, name, data))
    return out


def preview(application) -> dict | None:
    """Everything that would be sent, and every reason it may not be. None when the vacancy does not ask for email."""
    job, candidate = application.job, application.candidate
    found = instructions(job)
    if not found:
        return None
    belongs, why = domain_check(found["recipient"], job)
    attachments = _attachments(application, found)
    attached = {kind for kind, _, _ in attachments}
    problems = [f"Required attachment missing: {LABELS[kind]}" for kind in found["attachments"] if kind not in attached]
    if sum(len(data) for _, _, data in attachments) > MAX_ATTACHMENT_BYTES:
        problems.append("The attachments are larger than 10 MB together")
    if found["formats"] == ["docx"] and any(not n.endswith(".docx") for k, n, _ in attachments if k in ("resume", "cover_letter")):
        problems.append("The posting asks for Word documents and one could not be produced")
    account = account_for(candidate)
    if account is None:
        problems.append("No sending account is connected for this candidate")
    if not has_consent(candidate, CandidateConsent.Kind.SEND_EMAIL):  # type: ignore[arg-type]
        problems.append("The candidate has not authorised sending applications by email")
    subject = subject_for(found, job, candidate)
    earlier = EmailApplication.objects.filter(
        application__candidate=candidate, recipient__iexact=found["recipient"], subject=subject
    ).exclude(status__in=["failed", "dry_run"])
    if earlier.exclude(application=application).exists():
        problems.append("Duplicate: this message has already been sent to this address")
    reference = f" (reference {found['reference']})" if found["reference"] else ""
    listed = ", ".join(LABELS.get(kind, kind) for kind, _, _ in attachments)
    contact = "\n".join(v for v in (candidate.full_name, candidate.email, candidate.phone) if v)
    body = (
        f"Dear Hiring Team,\n\nPlease find attached my application for the position of {job.title}{reference}.\n\n"
        f"Attached: {listed}.\n\nThank you for your consideration.\n\n{contact}\n"
    )
    return {
        **found,
        "subject": subject,
        "body": body,
        "files": [(kind, name, len(data)) for kind, name, data in attachments],
        "attachments_data": attachments,
        "domain_ok": belongs,
        "domain_reason": why,
        "problems": problems,
    }


def unattended_blocks(view: dict) -> list[str]:
    """Without a person's approval the recipient must also be shown to belong to the employer."""
    return [] if view["domain_ok"] else [f"Check the recipient: {view['domain_reason']}"]


def build(account: SendingAccount, candidate, view: dict) -> EmailMessage:
    message = EmailMessage()
    message["From"] = formataddr((candidate.full_name, account.address))
    message["To"] = view["recipient"]
    message["Subject"] = view["subject"]
    message["Message-ID"] = make_msgid(domain=account.address.rsplit("@", 1)[-1])
    message.set_content(view["body"])
    for _, name, data in view["attachments_data"]:
        major, minor = TYPES.get(name.rsplit(".", 1)[-1].lower(), ("application", "octet-stream"))
        message.add_attachment(data, maintype=major, subtype=minor, filename=name)
    return message


def _report(data: bytes) -> tuple[str, str]:
    """('failed' | 'delivered' | '', diagnostic) from a delivery status notification."""
    message = BytesParser(policy=email_policy.default).parsebytes(data)
    if message.get_content_type() != "multipart/report":
        return "", ""
    for part in message.walk():
        if part.get_content_type() != "message/delivery-status":
            continue
        for block in cast(list[Message], part.get_payload()):
            action = str(block.get("Action", "")).strip().lower()
            if action in ("failed", "delivered"):
                return action, str(block.get("Diagnostic-Code", block.get("Status", "")))[:200]
    return "", ""


def delivery_report(candidate, data: bytes) -> EmailApplication | None:
    """Apply a bounce or delivery notice that quotes one of our Message-IDs. Returns the record it concerned."""
    from apps.notifications import service as notifications

    action, detail = _report(data)
    if not action:
        return None
    for record in EmailApplication.objects.filter(application__candidate=candidate, status__in=["accepted", "delivered"]):
        if record.message_id.strip("<>").encode() not in data:
            continue
        application = record.application
        record.status, record.detail = ("bounced" if action == "failed" else "delivered"), detail or record.detail
        record.save(update_fields=["status", "detail", "updated_at"])
        if action == "failed" and application.state == "EMAIL_SENT":
            application.review_reasons = [f"The email to {record.recipient} was returned: {detail or 'no reason given'}"]
            application.save(update_fields=["review_reasons", "updated_at"])
            transition(application, "SUBMISSION_FAILED", "bounce", reason=application.review_reasons[0])
            notifications.submission_problem(application, application.review_reasons[0])
        return record
    return None


def acknowledged(application, trigger: str = "employer_acknowledgement") -> None:
    """The employer replied that the application arrived: only now is it confirmed."""
    application.emails.filter(status__in=["accepted", "delivered"]).update(status="acknowledged")
    if application.state == "EMAIL_SENT":
        transition(application, "SUBMITTED_CONFIRMED", trigger)
        transition(application, "AWAITING_RESPONSE", trigger)
