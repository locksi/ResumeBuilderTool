"""Submission gates. Re-evaluated at preparation, approval, queueing and immediately before submit."""

import datetime as dt

from django.conf import settings
from django.utils import timezone

from apps.candidates.models import CandidateConsent, has_consent
from apps.core.models import SystemSetting

from .models import Application, ApplicationPolicy
from .states import COMMITTED_STATES, IN_FLIGHT_STATES


def policy_for(candidate) -> ApplicationPolicy:
    return ApplicationPolicy.objects.get_or_create(candidate=candidate)[0]


def set_global_kill_switch(on: bool):
    SystemSetting.objects.update_or_create(key="kill_switch", defaults={"value": on})


def global_kill_switch() -> bool:
    row = SystemSetting.objects.filter(key="kill_switch").first()
    return settings.GLOBAL_KILL_SWITCH or bool(row and row.value)


def company_key(name: str) -> str:
    return " ".join(
        w for w in name.lower().replace(".", " ").replace(",", " ").split() if w not in ("inc", "ltd", "limited", "llc", "corp")
    )


def hard_blocks(application: Application) -> list[str]:
    """Reasons that neither automation nor a user approval may override."""
    candidate, job = application.candidate, application.job
    candidate.refresh_from_db()
    job.refresh_from_db()
    policy = policy_for(candidate)
    reasons = []
    if global_kill_switch():
        reasons.append("Global kill switch is on")
    if candidate.kill_switch:
        reasons.append("Candidate kill switch is on")
    if job.source and job.source.kill_switch:
        reasons.append("Source kill switch is on")
    if job.status != "open":
        reasons.append("Vacancy is no longer open")
    if job.risk_status in ("HIGH_RISK", "BLOCKED"):
        reasons.append("Vacancy is flagged as high risk")
    if job.excluded:
        reasons.append("Job is on the exclusion list")
    preference = getattr(candidate, "preference", None)
    if preference and company_key(job.company) in {company_key(c) for c in preference.excluded_companies}:
        reasons.append("Company is on the exclusion list")
    if application.eligibility == "INELIGIBLE":
        reasons.append("Candidate is ineligible")
    if policy.allowed_countries and job.country and job.country not in policy.allowed_countries:
        reasons.append("Country is outside the allowed list")
    others = Application.objects.filter(candidate=candidate, state__in=COMMITTED_STATES).exclude(pk=application.pk)
    if job.company and others.filter(job__company__iexact=job.company, job__title__iexact=job.title).exists():
        reasons.append("Duplicate: already applying or applied to this role at this company")
    now = timezone.now()
    # An application counts from when it was submitted; one still in flight counts as today's.
    recent = [(_counts_from(a, now), company_key(a.job.company)) for a in others.select_related("job")]
    if sum(when > now - dt.timedelta(days=1) for when, _ in recent) >= policy.max_per_day:
        reasons.append("Daily application limit reached")
    week = [(when, co) for when, co in recent if when > now - dt.timedelta(days=7)]
    if len(week) >= policy.max_per_week:
        reasons.append("Weekly application limit reached")
    mine = company_key(job.company)
    if mine and sum(co == mine for _, co in week) >= policy.max_per_company_per_week:
        reasons.append("Weekly per-company limit reached")
    if (
        mine
        and policy.company_cooldown_days
        and any(co == mine and when > now - dt.timedelta(days=policy.company_cooldown_days) for when, co in recent)
    ):
        reasons.append("Company cooldown period is active")
    return reasons


def _counts_from(application: Application, now: dt.datetime) -> dt.datetime:
    if application.submitted_at:
        return application.submitted_at
    if application.state in IN_FLIGHT_STATES:
        return now
    # Outcome unknown: it may have been sent when it entered this state.
    latest = application.transitions.order_by("-created_at").first()
    return latest.created_at if latest else application.created_at


def automation_reasons(application: Application) -> list[str]:
    """Why this application may not be submitted without a person approving it."""
    policy = policy_for(application.candidate)
    reasons = []
    if policy.mode == ApplicationPolicy.Mode.MANUAL:
        reasons.append("Manual mode: approval required")
    if not policy.automatic_submission_enabled:
        reasons.append("Automatic submission is disabled")
    if not has_consent(application.candidate, CandidateConsent.Kind.AUTO_SUBMIT):  # type: ignore[arg-type]
        reasons.append("Candidate has not consented to automatic submission")
    allowed = {"ELIGIBLE"} if policy.require_verified_eligibility else {"ELIGIBLE", "LIKELY_ELIGIBLE"}
    if application.eligibility not in allowed:
        reasons.append(f"Eligibility is {application.eligibility or 'unknown'}")
    if (application.match_score or 0) < policy.min_match_score:
        reasons.append(f"Match score {application.match_score} is below {policy.min_match_score}")
    if (application.ats_score or 0) < policy.min_ats_score:
        reasons.append(f"ATS estimate {application.ats_score} is below {policy.min_ats_score}")
    if application.job.risk_status != "LOW_RISK":
        reasons.append("Vacancy has risk indicators")
    reasons += unresolved_questions(application)
    reasons += _gaps(application, policy.mode)
    return reasons


def _gaps(application: Application, mode: str) -> list[str]:
    """Both automatic modes stop on an unmet mandatory requirement; hybrid also stops on anything else ambiguous."""
    match = application.candidate.matches.filter(job=application.job).first()
    missing = match.details.get("missing_requirements", []) if match else []
    reasons = [f"Mandatory requirement not evidenced: {m['term']}" for m in missing if m["level"] == "mandatory"]
    if mode == ApplicationPolicy.Mode.HYBRID:
        if any(m["level"] != "mandatory" for m in missing):
            reasons.append("Hybrid mode: the vacancy asks for things your profile does not show")
        if (application.report.get("ai") or {}).get("provider") not in (None, "", "mock"):
            reasons.append("Hybrid mode: AI wording was used; read it before it is sent")
    return reasons


def unresolved_questions(application: Application) -> list[str]:
    return [f"Unanswered question: {a['question']}" for a in application.answers if not a.get("answer")]
