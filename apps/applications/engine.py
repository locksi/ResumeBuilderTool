"""Preparation, approval and submission of applications."""

import datetime as dt
import logging
import re

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.ats_engine.integrity import Evidence
from apps.ats_engine.models import ATSAssessment
from apps.ats_engine.optimizer import optimise
from apps.core import audit
from apps.core.storage import private_storage, read_private, save_private
from apps.jobs import matching
from apps.notifications import service as notifications
from apps.resumes.builder import from_profile
from apps.resumes.services import create_resume, export_version, save_version

from . import cover_letters, screening
from .automation import GenericFormAdapter, Plan, host_allowed
from .models import Application, ApplicationAttempt, ApplicationDocument, SubmissionEvidence
from .policy import automation_reasons, hard_blocks, policy_for, unresolved_questions
from .states import SUBMITTED_STATES, transition

log = logging.getLogger(__name__)


class ApplicationError(RuntimeError):
    pass


def create_application(candidate, job, actor=None) -> Application:
    if job.organization_id != candidate.organization_id:
        raise ApplicationError("Job belongs to another workspace")
    try:
        with transaction.atomic():
            application = Application.objects.create(candidate=candidate, job=job)
    except IntegrityError:
        raise ApplicationError("An application for this job already exists")
    audit.record("application.created", actor=actor, target=application)
    return application


def _slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", value).strip("_")[:50] or "document"


def _attach(application, kind: str, data: bytes, filename: str):
    path, digest = save_private(f"applications/{application.pk}", filename.rsplit(".", 1)[-1], data)
    application.documents.filter(kind=kind).delete()
    ApplicationDocument.objects.create(application=application, kind=kind, filename=filename, path=path, sha256=digest)


def prepare(application: Application, actor=None, template: str = "ats_standard") -> Application:
    """Build the whole package, then either queue it or ask for review."""
    candidate, job = application.candidate, application.job
    if application.state in ("DISCOVERED", "INELIGIBLE", "REVIEW_REQUIRED"):
        transition(application, "ELIGIBILITY_PENDING", "prepare", actor)
    evidence = Evidence(candidate)
    match = matching.match(candidate, job, evidence)
    application.eligibility, application.match_score = match.eligibility, match.score
    application.save(update_fields=["eligibility", "match_score", "updated_at"])
    if match.eligibility == "INELIGIBLE":
        failed = [c["reason"] for c in match.details["eligibility"]["checks"] if c["outcome"] == "fail"]
        application.review_reasons = failed
        application.save(update_fields=["review_reasons", "updated_at"])
        return transition(application, "INELIGIBLE", "eligibility", actor, "; ".join(failed))
    transition(application, "MATCHED", "eligibility", actor)
    transition(application, "RESUME_GENERATING", "prepare", actor)
    content, report = optimise(
        from_profile(candidate, template),
        job.analysis,
        candidate,
        template,
        {"page_size": "Letter" if job.country in ("US", "CA") else "A4"},
    )
    resume = create_resume(candidate, f"{job.title} — {job.company}"[:160], template, content=content, job=job, user=actor)
    resume.settings["page_size"] = "Letter" if job.country in ("US", "CA") else "A4"
    resume.save(update_fields=["settings"])
    version = save_version(
        resume,
        user=actor,
        note="Tailored for job",
        meta={"job_version": job.version, "ai": report["ai"], "optimiser_changes": report["improvements"]},
    )
    transition(application, "ATS_VALIDATING", "prepare", actor)
    export = export_version(version, "pdf")
    if not export.validation["ok"]:
        application.review_reasons = ["The generated resume failed export validation"]
    result = report["result"]
    ATSAssessment.objects.create(
        candidate=candidate, resume_version=version, job=job, overall=result["overall"], result=result, scoring_version=result["version"]
    )
    letter = cover_letters.create(candidate, job)
    base = _slug(candidate.full_name)
    _attach(application, "resume", read_private(export.path), f"{base}_Resume_{_slug(job.company)}.pdf")
    _attach(application, "cover_letter", cover_letters.render(letter, "pdf"), f"{base}_Cover_Letter_{_slug(job.company)}.pdf")
    application.resume_version, application.cover_letter, application.ats_score = version, letter, result["overall"]
    application.answers = [screening.answer(q, candidate, evidence) for q in job.analysis.get("screening_questions", [])]
    application.report = {
        k: report[k]
        for k in (
            "original_score",
            "optimised_score",
            "comparison",
            "improvements",
            "keywords_added",
            "missing_qualifications",
            "rejected",
            "ai",
        )
    }
    application.save()
    transition(application, "PACKAGE_READY", "prepare", actor)
    reasons = (
        hard_blocks(application) + automation_reasons(application) + report["result"]["blocking"] + report["result"]["integrity_problems"]
    )
    if not export.validation["ok"]:
        reasons.append("The generated resume failed export validation")
    application.review_reasons = reasons
    application.save(update_fields=["review_reasons", "updated_at"])
    if reasons:
        transition(application, "REVIEW_REQUIRED", "policy", actor, "; ".join(reasons))
        notifications.review_required(application)
    else:
        transition(application, "APPROVED", "policy_auto_approval")
        queue(application)
    return application


def approve(application: Application, user) -> Application:
    """A person approves. Hard blocks and unanswered questions still apply."""
    if application.state != "REVIEW_REQUIRED":
        raise ApplicationError(f"Only applications awaiting review can be approved (state: {application.state})")
    if application.resume_version_id is None:
        raise ApplicationError("Prepare the application first")
    problems = hard_blocks(application) + unresolved_questions(application)
    if problems:
        raise ApplicationError("; ".join(problems))
    application.approved_by = user
    application.save(update_fields=["approved_by", "updated_at"])
    transition(application, "APPROVED", "user_approval", user)
    return queue(application, user)


def queue(application: Application, actor=None) -> Application:
    from .tasks import submit_application

    transition(application, "QUEUED", "queue", actor)
    pk = str(application.pk)
    transaction.on_commit(lambda: submit_application.delay(pk))
    return application


def cancel(application: Application, user, withdraw: bool = False):
    target = "WITHDRAWN" if application.state in SUBMITTED_STATES or withdraw else "CANCELLED"
    return transition(application, target, "user", user)


def _profile_fields(candidate) -> dict:
    parts = candidate.full_name.split()
    return {
        "full_name": candidate.full_name,
        "first_name": parts[0] if parts else "",
        "last_name": parts[-1] if len(parts) > 1 else "",
        "email": candidate.email,
        "phone": candidate.phone,
        "linkedin": candidate.linkedin_url,
        "github": candidate.github_url,
        "portfolio": candidate.portfolio_url,
        "city": candidate.city,
        "country": candidate.country,
    }


def _to_review(application, reason: str, reasons: list[str] | None = None):
    application.review_reasons = reasons or [reason]
    application.save(update_fields=["review_reasons", "updated_at"])
    transition(application, "REVIEW_REQUIRED", "submission", reason=reason)
    notifications.review_required(application)


def submit(application_id) -> str:
    """Submit one QUEUED application. Safe to call twice: only one caller can claim it."""
    with transaction.atomic():
        application = Application.objects.select_for_update().get(pk=application_id)
        if application.state != "QUEUED":
            return f"skipped: {application.state}"
        transition(application, "PREPARING", "worker")
    candidate, job = application.candidate, application.job
    if blocks := hard_blocks(application):
        _to_review(application, "; ".join(blocks), blocks)
        return "blocked"
    if not application.approved_by_id and (reasons := automation_reasons(application)):
        _to_review(application, "; ".join(reasons), reasons)
        return "blocked"
    url = job.apply_url or job.url
    if not url or not host_allowed(url):
        _to_review(application, "Manual hand-off: download the documents and apply on the employer's site")
        application.adapter = "manual_handoff"
        application.save(update_fields=["adapter", "updated_at"])
        return "handoff"

    documents = {d.kind: d for d in application.documents.all()}
    policy = policy_for(candidate)
    plan = Plan(
        url=url,
        fields=_profile_fields(candidate),
        dry_run=policy.dry_run,
        resume_path=private_storage().path(documents["resume"].path) if "resume" in documents else "",
        cover_letter_path=private_storage().path(documents["cover_letter"].path) if "cover_letter" in documents else "",
        cover_letter_text=application.cover_letter.text if application.cover_letter else "",
        known_answers=application.answers,
    )
    known = {screening.normalise(a["question"]): a["answer"] for a in application.answers if a.get("answer")}

    def answer_question(label: str) -> str:
        return known.get(screening.normalise(label)) or screening.answer(label, candidate)["answer"]

    def before_submit() -> list[str]:
        fresh = Application.objects.select_related("candidate", "job").get(pk=application.pk)
        if fresh.state != "PREPARING":
            return [f"Application state changed to {fresh.state}"]
        blocks = hard_blocks(fresh)
        if not fresh.approved_by_id:
            blocks += automation_reasons(fresh)
        if not blocks:
            transition(fresh, "READY_TO_SUBMIT", "adapter")
            # Recorded before the click, so a crash from here on is treated as uncertain.
            transition(fresh, "SUBMITTING", "adapter")
        return blocks

    attempt = ApplicationAttempt.objects.create(application=application, adapter=GenericFormAdapter.name, dry_run=policy.dry_run)
    result = GenericFormAdapter(answer_question, before_submit).run(plan)
    attempt.outcome, attempt.log = result.status, [*result.log, result.reason]
    attempt.save()
    application.refresh_from_db()
    application.adapter = GenericFormAdapter.name
    shot = save_private(f"evidence/{application.pk}", "png", result.screenshot)[0] if result.screenshot else ""
    SubmissionEvidence.objects.create(
        application=application, kind=result.status, text=result.confirmation_text or result.reason, screenshot_path=shot
    )

    if result.status == "confirmed":
        application.submitted_at, application.confirmation_reference = timezone.now(), result.reference
        application.review_reasons = []
        application.save()
        transition(application, "SUBMITTED_CONFIRMED", "confirmation", evidence={"reference": result.reference})
        notifications.application_submitted(application)
        transition(application, "AWAITING_RESPONSE", "confirmation")
    elif result.status == "uncertain":
        application.save()
        transition(application, "SUBMISSION_UNCERTAIN", "adapter", reason=result.reason)
        notifications.submission_problem(application, result.reason)
    elif result.status == "failed":
        application.review_reasons = [result.reason]
        application.save()
        transition(application, "SUBMISSION_FAILED", "adapter", reason=result.reason)
        notifications.submission_problem(application, result.reason)
    else:
        if result.unanswered:
            known_questions = {a["question"] for a in application.answers}
            application.answers += [screening.answer(q, candidate) for q in result.unanswered if q not in known_questions]
        application.save()
        _to_review(application, result.reason, [result.reason, *[f"Unanswered question: {q}" for q in result.unanswered]])
    return result.status


def reconcile(application: Application, user, submitted: bool, note: str):
    """A person settles an uncertain submission after checking with the employer."""
    if application.state != "SUBMISSION_UNCERTAIN":
        raise ApplicationError("Only uncertain submissions can be reconciled")
    if not note.strip():
        raise ApplicationError("Record how this was confirmed")
    SubmissionEvidence.objects.create(application=application, kind="manual_reconciliation", text=note)
    if submitted:
        application.submitted_at = application.submitted_at or timezone.now()
        application.save(update_fields=["submitted_at", "updated_at"])
        transition(application, "SUBMITTED_CONFIRMED", "reconciliation", user, note)
        notifications.application_submitted(application)
        return transition(application, "AWAITING_RESPONSE", "reconciliation", user)
    return transition(application, "SUBMISSION_FAILED", "reconciliation", user, note)


def record_manual_submission(application: Application, user, reference: str = ""):
    """The user applied on the employer's site themselves."""
    if application.state != "REVIEW_REQUIRED":
        raise ApplicationError("Only applications awaiting review can be marked as submitted")
    application.submitted_at, application.confirmation_reference, application.adapter = timezone.now(), reference[:200], "manual_handoff"
    application.review_reasons = []
    application.save()
    SubmissionEvidence.objects.create(application=application, kind="user_reported", text=f"Reported by {user.email}")
    transition(application, "SUBMITTED_CONFIRMED", "user_reported", user)
    notifications.application_submitted(application)
    return transition(application, "AWAITING_RESPONSE", "user_reported", user)


def reconcile_stuck(minutes: int = 15) -> int:
    """A worker that died mid-submission leaves an uncertain outcome; one that died earlier is safe to review."""
    cutoff = timezone.now() - dt.timedelta(minutes=minutes)
    count = 0
    for application in Application.objects.filter(state__in=["PREPARING", "READY_TO_SUBMIT", "SUBMITTING"], updated_at__lt=cutoff):
        latest = application.transitions.order_by("-created_at").first()
        if latest and latest.created_at >= cutoff:
            continue
        if application.state == "SUBMITTING":
            transition(application, "SUBMISSION_UNCERTAIN", "reconciler", reason="Worker stopped during submission")
        else:
            transition(application, "REVIEW_REQUIRED", "reconciler", reason="Worker stopped before submission")
        count += 1
    return count
