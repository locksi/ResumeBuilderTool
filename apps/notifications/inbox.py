"""Recruiter message classification and association. Uploaded .eml files or pasted text only;
no mailbox is connected. Replies are never sent."""

import email
import hashlib
import re
from email import policy

from apps.applications.email_application import acknowledged
from apps.applications.states import SUBMITTED_STATES, TRANSITIONS, transition
from apps.candidates.models import CandidateConsent, has_consent
from apps.jobs.sources import html_to_text

from . import service
from .models import RecruiterMessage

RULES = [
    (
        "rejection",
        r"unfortunately|regret to inform|not (be )?(moving|proceeding|progressing) (forward )?with|decided (to )?(move forward|proceed) with other|position has been filled|unsuccessful|not (been )?selected",
        0.92,
    ),
    ("offer", r"(pleased|delighted|happy) to (offer|extend)[^.\n]{0,40}(position|role|offer)|offer of employment|your offer letter", 0.9),
    (
        "assessment",
        r"(complete|take|invited to)[^.\n]{0,40}(assessment|coding (test|challenge)|aptitude test|skills test)|hackerrank|codility",
        0.88,
    ),
    (
        "interview_invitation",
        r"(invite|like|love) (you )?(to|for) (an? )?([\w-]+ )?interview|schedule (an? )?(interview|call|phone screen)|interview invitation|your availability for",
        0.88,
    ),
    (
        "information_request",
        r"(please (send|provide|share|upload)|we (need|require))[^.\n]{0,50}(document|reference|information|certificate|transcript)",
        0.8,
    ),
    ("under_review", r"(under|in) review|(is|are) reviewing your (application|profile)|shortlist", 0.75),
    ("acknowledgement", r"(received|thank you for) (your )?(application|applying)|application (has been )?received", 0.85),
]
NEW_STATE = {
    "rejection": "REJECTED",
    "offer": "OFFER_RECEIVED",
    "interview_invitation": "INTERVIEW_REQUESTED",
    "assessment": "UNDER_REVIEW",
    "under_review": "UNDER_REVIEW",
}


class ConsentMissing(PermissionError):
    pass


def classify(subject: str, body: str) -> tuple[str, float]:
    text = f"{subject}\n{body}"
    hits = [(name, weight) for name, pattern, weight in RULES if re.search(pattern, text, re.I)]
    if not hits:
        return "general", 0.4
    name, weight = hits[0]
    # An acknowledgement footer alongside a rejection is normal; conflicting outcomes are not.
    outcomes = {n for n, _ in hits} & {"rejection", "offer", "interview_invitation"}
    return name, 0.5 if len(outcomes) > 1 else weight


def associate(candidate, sender: str, subject: str, body: str):
    text = f"{subject}\n{body}".lower()
    domain = sender.rsplit("@", 1)[-1].strip("> ").lower()
    scored = []
    for application in candidate.applications.filter(state__in=SUBMITTED_STATES).select_related("job"):
        job, value = application.job, 0.0
        if application.confirmation_reference and application.confirmation_reference.lower() in text:
            value += 0.7
        company = re.sub(r"\b(ltd|limited|inc|llc)\b\.?", "", job.company.lower()).strip()
        if company and company in text:
            value += 0.35
        if company and re.sub(r"\W", "", company) in re.sub(r"\W", "", domain):
            value += 0.25
        if job.title.lower() in text:
            value += 0.3
        if value:
            scored.append((min(value, 1.0), application))
    scored.sort(key=lambda s: s[0], reverse=True)
    if not scored:
        return None, 0.0
    best, application = scored[0]
    if len(scored) > 1 and best - scored[1][0] < 0.2:
        best = min(best, 0.4)  # two applications fit about equally well
    return application, best


def parse_eml(data: bytes) -> dict:
    message = email.message_from_bytes(data, policy=policy.default)
    part = message.get_body(preferencelist=("plain", "html"))
    body = part.get_content() if part else ""
    if part and part.get_content_type() == "text/html":
        body = html_to_text(body)
    return {
        "message_id": str(message.get("Message-ID", "")),
        "sender": str(message.get("From", "")),
        "subject": str(message.get("Subject", "")),
        "body": body,
    }


def ingest(candidate, sender: str, subject: str, body: str, message_id: str = "") -> RecruiterMessage:
    if not has_consent(candidate, CandidateConsent.Kind.EMAIL_MONITORING):  # type: ignore[arg-type]
        raise ConsentMissing("The candidate has not consented to recruiter email analysis")
    message_id = message_id.strip()[:255] or hashlib.sha256(f"{sender}|{subject}|{body}".encode()).hexdigest()
    if existing := candidate.recruiter_messages.filter(message_id=message_id).first():
        return existing
    classification, confidence = classify(subject, body)
    application, strength = associate(candidate, sender, subject, body)
    message = RecruiterMessage.objects.create(
        candidate=candidate,
        application=application,
        message_id=message_id,
        sender=sender[:255],
        subject=subject[:300],
        body=body[:20000],
        classification=classification,
        confidence=confidence,
        association_confidence=strength,
    )
    # A reply from the address the application was sent to, about that application, confirms it arrived.
    if application is not None and classification == "acknowledgement" and strength >= 0.7:
        if application.emails.filter(recipient__iendswith="@" + sender.rsplit("@", 1)[-1].strip("> ")).exists():
            acknowledged(application)
    # A sender address can be forged: only modest, unambiguous updates happen automatically.
    target = NEW_STATE.get(classification)
    certain = application is not None and confidence >= 0.85 and strength >= 0.7
    if certain and target in ("REJECTED", "INTERVIEW_REQUESTED") and target in TRANSITIONS[application.state]:
        transition(application, target, "recruiter_email", evidence={"message": str(message.pk)})
        message.needs_review = False
    else:
        message.needs_review = classification not in ("general", "acknowledgement") or application is None
    message.save(update_fields=["needs_review", "updated_at"])
    if classification not in ("general", "acknowledgement"):
        service.recruiter_response(message)
    return message


def confirm(message: RecruiterMessage, user, application) -> None:
    """A person confirms which application a message belongs to and applies its status."""
    if application.candidate_id != message.candidate_id:
        raise PermissionError("Application belongs to another candidate")
    message.application, message.needs_review = application, False
    message.save(update_fields=["application", "needs_review", "updated_at"])
    target = NEW_STATE.get(message.classification)
    if target and target in TRANSITIONS[application.state]:
        transition(application, target, "recruiter_email_confirmed", user)
