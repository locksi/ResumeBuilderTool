import datetime as dt

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Membership, User
from apps.applications.models import Application, Appointment
from apps.core.storage import read_private

from . import smtp
from .models import NotificationOutbox

MAX_ATTEMPTS = 5
LOCAL_HOSTS = {"localhost", "127.0.0.1", "mailpit", "development-mail"}


def recipients(candidate) -> list:
    members = Membership.objects.filter(organization_id=candidate.organization_id, role__in=["owner", "admin", "member"]).select_related(
        "user"
    )
    granted = [g.user for g in candidate.access_grants.select_related("user")]
    return list({u.pk: u for u in [m.user for m in members] + granted}.values())


def enqueue(user, kind: str, key: str, subject: str, body: str, candidate=None, attachments=None) -> NotificationOutbox:
    return NotificationOutbox.objects.get_or_create(
        dedupe_key=f"{key}:{user.pk}"[:200],
        defaults={
            "user": user,
            "candidate": candidate,
            "kind": kind,
            "subject": subject[:250].replace("\n", " "),
            "body": body,
            "attachments": attachments or [],
        },
    )[0]


def application_submitted(application):
    job, candidate = application.job, application.candidate
    salary = job.analysis.get("salary") or {}
    lines = [
        f"Candidate: {candidate.full_name}",
        f"Job title: {job.title}",
        f"Company: {job.company}",
        f"Location: {job.location or 'not stated'} ({'remote' if job.is_remote else 'on-site or hybrid'})",
        f"Employment type: {', '.join(job.analysis.get('employment_types', [])) or 'not stated'}",
        f"Advertised salary: {salary.get('evidence', 'not stated')}",
        f"Salary currency: {salary.get('currency') or 'not stated'}",
        f"Job description: {job.url or 'pasted text'}",
        f"Source: {job.origin}",
        f"Submitted: {application.submitted_at:%Y-%m-%d %H:%M} UTC",
        f"Job match score: {application.match_score}",
        f"Estimated ATS compatibility: {application.ats_score} (internal estimate)",
        f"Eligibility: {application.eligibility}",
        f"Confirmation reference: {application.confirmation_reference or 'none shown'}",
        f"Track it: {settings.SITE_URL}/applications/{application.pk}/",
    ]
    for user in recipients(candidate):
        if not user.notify_application_submitted:
            continue
        files = [{"path": d.path, "filename": d.filename} for d in application.documents.all()] if user.attach_documents_to_email else []
        extra = (
            []
            if files
            else ["", "Submitted documents (sign-in required):"]
            + [f"{settings.SITE_URL}/applications/documents/{d.pk}/" for d in application.documents.all()]
        )
        enqueue(
            user,
            "application_submitted",
            f"submitted:{application.pk}",
            f"{'Application emailed' if application.state == 'EMAIL_SENT' else 'Successfully Applied'} — {job.title} — {job.company}",
            "\n".join(lines + extra),
            candidate,
            files,
        )


def review_required(application):
    for user in recipients(application.candidate):
        if user.notify_review_required:
            body = "\n".join(application.review_reasons) + f"\n\n{settings.SITE_URL}/applications/{application.pk}/"
            enqueue(
                user,
                "review_required",
                f"review:{application.pk}:{len(application.transitions.all())}",
                f"Review needed — {application.job.title} — {application.job.company}",
                body,
                application.candidate,
            )


def submission_problem(application, reason: str):
    for user in recipients(application.candidate):
        enqueue(
            user,
            "submission_problem",
            f"problem:{application.pk}:{len(application.transitions.all())}",
            f"Submission {application.state.lower().replace('_', ' ')} — {application.job.title}",
            f"{reason}\n\n{settings.SITE_URL}/applications/{application.pk}/",
            application.candidate,
        )


def recruiter_response(message):
    for user in recipients(message.candidate):
        enqueue(
            user,
            "recruiter_response",
            f"message:{message.pk}",
            f"{message.classification.replace('_', ' ').title()} — {message.subject}",
            f"From {message.sender}\nReview it: {settings.SITE_URL}/applications/messages/",
            message.candidate,
        )


def security_alert(user, what: str) -> None:
    enqueue(
        user,
        "security",
        f"security:{user.pk}:{timezone.now():%Y%m%d%H%M%S%f}",
        f"Security notice: {what}",
        f"{what} on your CareerPilot account. If this was not you, change your password and sign out other browsers:\n"
        f"{settings.SITE_URL}/settings/",
    )


def source_failing(source) -> None:
    """Once per run of failures, when a source has failed three times in a row."""
    managers = Membership.objects.filter(organization_id=source.organization_id, role__in=["owner", "admin"]).select_related("user")
    for membership in managers:
        enqueue(
            membership.user,
            "source_failure",
            f"source:{source.pk}:{timezone.now():%Y-%m-%d}",
            f"Job source is failing: {source.kind} {source.identifier}",
            f"{source.last_error}\n{settings.SITE_URL}/jobs/",
        )


def ai_budget_reached(reason: str) -> None:
    for user in User.objects.filter(is_staff=True, is_active=True):
        enqueue(user, "ai_budget", f"ai-budget:{timezone.localdate()}", reason, f"{settings.SITE_URL}/settings/ai/")


def delivery_allowed() -> bool:
    """Real mail servers are used only when explicitly enabled."""
    current = smtp.effective()
    if settings.EMAIL_ALLOW_REAL or (current["source"] == "environment" and not settings.EMAIL_BACKEND.endswith("smtp.EmailBackend")):
        return True
    return current["host"] in LOCAL_HOSTS


def follow_up_reminders() -> int:
    """One reminder per application that has had no reply for the candidate's chosen number of days."""
    waiting = Application.objects.filter(state__in=["AWAITING_RESPONSE", "EMAIL_SENT"], submitted_at__isnull=False).select_related(
        "job", "candidate__policy"
    )
    count = 0
    for application in waiting:
        policy = getattr(application.candidate, "policy", None)
        days = policy.follow_up_days if policy else 10
        if not days or timezone.now() - application.submitted_at < dt.timedelta(days=days) or application.messages.exists():
            continue
        for user in recipients(application.candidate):
            before = NotificationOutbox.objects.count()
            enqueue(
                user,
                "follow_up",
                f"followup:{application.pk}",
                f"No reply yet — {application.job.title} — {application.job.company}",
                f"Submitted {application.submitted_at:%Y-%m-%d}. Consider a short follow-up.\n"
                f"{settings.SITE_URL}/applications/{application.pk}/",
                application.candidate,
            )
            count += NotificationOutbox.objects.count() - before
    return count


def appointment_reminders() -> int:
    """A day's notice of interviews, assessments and follow-ups the person entered."""
    now = timezone.now()
    due = Appointment.objects.filter(done_at__isnull=True, due_at__gt=now, due_at__lte=now + dt.timedelta(hours=24)).select_related(
        "application__job", "application__candidate"
    )
    count = 0
    for item in due:
        application = item.application
        when = timezone.localtime(item.due_at)
        for user in recipients(application.candidate):
            before = NotificationOutbox.objects.count()
            enqueue(
                user,
                "appointment",
                f"appointment:{item.pk}:{item.due_at:%Y%m%d%H%M}",
                f"{item.get_kind_display()} {when:%d %b %H:%M %Z} — {application.job.title} — {application.job.company}",
                f"{item.details}\n{settings.SITE_URL}/applications/{application.pk}/",
                application.candidate,
            )
            count += NotificationOutbox.objects.count() - before
    return count


def deadline_reminders(days: int = 3) -> int:
    """Vacancies about to close for which an application is prepared but not yet sent."""
    today = timezone.localdate()
    unsent = Application.objects.filter(state__in=["REVIEW_REQUIRED", "APPROVED"]).select_related("job", "candidate")
    count = 0
    for application in unsent:
        job = application.job
        closes = []
        if stated := job.analysis.get("deadline"):
            closes.append(dt.date.fromisoformat(stated))
        if job.expires_at:
            closes.append(timezone.localtime(job.expires_at).date())
        if not closes or not 0 <= (min(closes) - today).days <= days:
            continue
        for user in recipients(application.candidate):
            before = NotificationOutbox.objects.count()
            enqueue(
                user,
                "deadline",
                f"deadline:{application.pk}:{min(closes)}",
                f"Closes {min(closes):%d %b} and not sent — {job.title} — {job.company}",
                f"{settings.SITE_URL}/applications/{application.pk}/",
                application.candidate,
            )
            count += NotificationOutbox.objects.count() - before
    return count


def deliver_pending(limit: int = 50) -> dict:
    counts = {"sent": 0, "failed": 0, "held": 0}
    if not delivery_allowed():
        counts["held"] = NotificationOutbox.objects.filter(status="pending").count()
        return counts
    now = timezone.now()
    ids = list(NotificationOutbox.objects.filter(status="pending").exclude(next_attempt_at__gt=now).values_list("pk", flat=True)[:limit])
    for pk in ids:
        with transaction.atomic():
            item = NotificationOutbox.objects.select_for_update(skip_locked=True).filter(pk=pk, status="pending").first()
            if item is None:
                continue
            item.attempts += 1
            try:
                message = EmailMessage(item.subject, item.body, smtp.effective()["sender"], [item.user.email], connection=smtp.connection())
                for attachment in item.attachments:
                    message.attach(attachment["filename"], read_private(attachment["path"]), "application/pdf")
                message.send()
                item.status, item.sent_at, item.error = "sent", timezone.now(), ""
                counts["sent"] += 1
            except Exception as exc:
                item.error = type(exc).__name__
                item.status = "failed" if item.attempts >= MAX_ATTEMPTS else "pending"
                item.next_attempt_at = timezone.now() + dt.timedelta(minutes=2**item.attempts)
                counts["failed"] += 1
            item.save()
    return counts
