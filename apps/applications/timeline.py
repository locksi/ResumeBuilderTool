"""What happened to an application, what is coming up, and how long employers take to answer.

Nothing here sends anything to an employer: follow-ups are drafts the person sends from their own mail program.
"""

import datetime as dt
import statistics
from email.message import EmailMessage
from email.policy import SMTP
from typing import NamedTuple

from django.utils import timezone

from apps.analytics.metrics import MIN_SAMPLE, RESPONDED

from .models import Appointment


class Event(NamedTuple):
    at: dt.datetime
    kind: str
    text: str
    upcoming: bool = False


def timeline(application) -> list[Event]:
    """Every recorded event, oldest first. Scheduled items appear at their due time."""
    now = timezone.now()
    events = [Event(application.created_at, "created", "Application record created")]
    for t in application.transitions.all():
        events.append(Event(t.created_at, "status", f"{t.previous} → {t.new} ({t.trigger.replace('_', ' ')}) {t.reason}".strip()))
    for attempt in application.attempts.all():
        mode = " (dry run)" if attempt.dry_run else ""
        events.append(Event(attempt.created_at, "attempt", f"Submission attempt by {attempt.adapter}{mode}"))
    for email in application.emails.all():
        events.append(Event(email.created_at, "email", f"Application email to {email.recipient}: {email.status.replace('_', ' ')}"))
    for message in application.messages.all():
        label = message.classification.replace("_", " ")
        events.append(Event(message.created_at, "message", f"From {message.sender}: {message.subject} ({label})"))
    for evidence in application.evidence.all():
        events.append(Event(evidence.created_at, "evidence", f"{evidence.kind.replace('_', ' ')}: {evidence.text[:160]}"))
    for item in application.appointments.all():
        name = item.get_kind_display()
        events.append(Event(item.created_at, "note", f"{name} recorded" + (f": {item.details}" if item.details else "")))
        if item.done_at:
            events.append(Event(item.done_at, "done", f"{name} marked done"))
        elif item.due_at:
            events.append(Event(item.due_at, "scheduled", f"{name} due", upcoming=item.due_at > now))
    return sorted(events, key=lambda e: e.at)


def add(application, kind: str, due_at: dt.datetime | None, details: str, user) -> Appointment:
    if kind not in Appointment.Kind.values:
        raise ValueError("Unknown kind of entry")
    if kind != Appointment.Kind.CONTACT and due_at is None:
        raise ValueError("Give a date and time")
    return Appointment.objects.create(application=application, kind=kind, due_at=due_at, details=details.strip()[:2000], created_by=user)


def follow_up_draft(application) -> dict:
    """A short enquiry built only from the application record."""
    job, candidate = application.job, application.candidate
    when = f" on {application.submitted_at.day} {application.submitted_at:%B %Y}" if application.submitted_at else ""
    reference = f" (reference {application.confirmation_reference})" if application.confirmation_reference else ""
    sent = application.emails.order_by("-created_at").first()
    body = (
        f"Dear {job.company or 'Hiring'} team,\n\n"
        f"I applied for the {job.title} position{when}{reference} and wanted to ask whether there is any update on my "
        "application. I remain interested in the role and can send anything else you need.\n\n"
        f"Kind regards,\n{candidate.full_name}\n"
    )
    return {"recipient": sent.recipient if sent else "", "subject": f"Following up: {job.title}{reference}", "body": body}


def follow_up_eml(application) -> bytes:
    draft = follow_up_draft(application)
    message = EmailMessage()
    message["X-Unsent"] = "1"
    message["From"] = application.candidate.email
    if draft["recipient"]:
        message["To"] = draft["recipient"]
    message["Subject"] = draft["subject"].replace("\n", " ")
    message.set_content(draft["body"])
    return message.as_bytes(policy=SMTP)


def response_times(applications) -> list[dict]:
    """Days from submission to the first reply that was recorded here, per vacancy source.

    A reply is a linked message or a status that only an employer's answer produces. Applications still waiting are
    counted but not included in the median, so the figure describes replies received, not the chance of one.
    """
    by_source: dict[str, dict] = {}
    for a in applications:
        if not a.submitted_at:
            continue
        row = by_source.setdefault(a.job.origin, {"source": a.job.origin, "submitted": 0, "days": []})
        row["submitted"] += 1
        replies = [m.created_at for m in a.messages.all()] + [t.created_at for t in a.transitions.all() if t.new in RESPONDED]
        if replies:
            row["days"].append(max(0.0, (min(replies) - a.submitted_at).total_seconds() / 86400))
    return [
        {
            "source": r["source"],
            "submitted": r["submitted"],
            "replied": len(r["days"]),
            "median_days": round(statistics.median(r["days"]), 1) if r["days"] else None,
            "small_sample": len(r["days"]) < MIN_SAMPLE,
        }
        for r in sorted(by_source.values(), key=lambda r: -r["submitted"])
    ]
