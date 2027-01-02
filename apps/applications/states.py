"""Explicit application state machine. All state changes go through transition()."""

from django.db import transaction

from apps.core import audit

from .models import Application, ApplicationStateTransition

_END = {"WITHDRAWN", "EXPIRED", "CANCELLED"}
_PRE = {"CANCELLED", "EXPIRED"}
_POST_RESPONSE = {"UNDER_REVIEW", "INTERVIEW_REQUESTED", "REJECTED", "OFFER_RECEIVED", "WITHDRAWN"}

TRANSITIONS: dict[str, set[str]] = {
    "DISCOVERED": {"ELIGIBILITY_PENDING"} | _PRE,
    "ELIGIBILITY_PENDING": {"INELIGIBLE", "MATCHED"} | _PRE,
    "INELIGIBLE": {"ELIGIBILITY_PENDING"} | _PRE,
    "MATCHED": {"RESUME_GENERATING"} | _PRE,
    "RESUME_GENERATING": {"ATS_VALIDATING"} | _PRE,
    "ATS_VALIDATING": {"PACKAGE_READY"} | _PRE,
    "PACKAGE_READY": {"REVIEW_REQUIRED", "APPROVED"} | _PRE,
    "REVIEW_REQUIRED": {"APPROVED", "ELIGIBILITY_PENDING", "SUBMITTED_CONFIRMED"} | _PRE,
    "APPROVED": {"QUEUED", "REVIEW_REQUIRED"} | _PRE,
    "QUEUED": {"PREPARING", "REVIEW_REQUIRED"} | _PRE,
    "PREPARING": {"READY_TO_SUBMIT", "REVIEW_REQUIRED", "SUBMISSION_FAILED", "CANCELLED"},
    "READY_TO_SUBMIT": {"SUBMITTING", "REVIEW_REQUIRED", "CANCELLED"},
    "SUBMITTING": {"SUBMITTED_CONFIRMED", "EMAIL_SENT", "SUBMISSION_UNCERTAIN", "SUBMISSION_FAILED"},
    # Uncertain is resolved only by evidence or a person; it is never re-queued automatically.
    "SUBMISSION_UNCERTAIN": {"SUBMITTED_CONFIRMED", "SUBMISSION_FAILED"},
    "SUBMISSION_FAILED": {"REVIEW_REQUIRED"} | _PRE,
    "SUBMITTED_CONFIRMED": {"AWAITING_RESPONSE"},
    # A mail server accepted the application. An acknowledgement confirms it; a bounce fails it.
    "EMAIL_SENT": _POST_RESPONSE | {"SUBMITTED_CONFIRMED", "SUBMISSION_FAILED", "EXPIRED"},
    "AWAITING_RESPONSE": _POST_RESPONSE | {"EXPIRED"},
    "UNDER_REVIEW": _POST_RESPONSE,
    "INTERVIEW_REQUESTED": {"INTERVIEW_SCHEDULED", "REJECTED", "OFFER_RECEIVED", "WITHDRAWN"},
    "INTERVIEW_SCHEDULED": {"INTERVIEW_REQUESTED", "REJECTED", "OFFER_RECEIVED", "WITHDRAWN"},
    "REJECTED": set(),
    "OFFER_RECEIVED": {"OFFER_ACCEPTED", "OFFER_DECLINED", "WITHDRAWN"},
    "OFFER_ACCEPTED": set(),
    "OFFER_DECLINED": set(),
    **{state: set() for state in _END},
}
SUBMITTED_STATES = {
    "EMAIL_SENT",
    "SUBMITTED_CONFIRMED",
    "AWAITING_RESPONSE",
    "UNDER_REVIEW",
    "INTERVIEW_REQUESTED",
    "INTERVIEW_SCHEDULED",
    "REJECTED",
    "OFFER_RECEIVED",
    "OFFER_ACCEPTED",
    "OFFER_DECLINED",
}
# States that count against submission limits (a submission may have happened or is about to).
COMMITTED_STATES = SUBMITTED_STATES | {"QUEUED", "PREPARING", "READY_TO_SUBMIT", "SUBMITTING", "SUBMISSION_UNCERTAIN", "APPROVED"}


# Approved or being sent: these count as happening now, however long ago they were prepared.
IN_FLIGHT_STATES = COMMITTED_STATES - SUBMITTED_STATES - {"SUBMISSION_UNCERTAIN"}


class InvalidTransition(ValueError):
    pass


@transaction.atomic
def transition(application: Application, new: str, trigger: str, actor=None, reason: str = "", evidence: dict | None = None) -> Application:
    current = Application.objects.select_for_update().get(pk=application.pk).state
    if new not in TRANSITIONS.get(current, set()):
        raise InvalidTransition(f"Cannot move from {current} to {new}")
    Application.objects.filter(pk=application.pk).update(state=new)
    application.state = new
    ApplicationStateTransition.objects.create(
        application=application,
        previous=current,
        new=new,
        trigger=trigger,
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        reason=reason,
        evidence=evidence or {},
    )
    audit.record("application.state", actor=actor, target=application, previous=current, new=new, trigger=trigger)
    return application
