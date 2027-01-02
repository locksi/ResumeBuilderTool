"""Preparation, approval and submission of applications."""

import datetime as dt
import logging
import re

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.ats_engine.integrity import Evidence
from apps.ats_engine.models import ATSAssessment
from apps.ats_engine.optimizer import assess, optimise
from apps.core import audit
from apps.core.storage import local_copies, read_private, save_private
from apps.jobs import matching
from apps.jobs.models import JobMatch
from apps.notifications import service as notifications
from apps.resumes.builder import from_profile
from apps.resumes.schema import ResumeContent
from apps.resumes.services import create_resume, export_version, save_version

from . import cover_letters, email_application, mail_transport, screening
from .automation import GenericFormAdapter, Plan
from .models import (
    Application,
    ApplicationAttempt,
    ApplicationDocument,
    ApplicationPolicy,
    CoverLetter,
    EmailApplication,
    SubmissionEvidence,
)
from .policy import automation_reasons, global_kill_switch, hard_blocks, policy_for, unresolved_questions
from .routes import route_for
from .states import SUBMITTED_STATES, transition

logger = logging.getLogger(__name__)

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


def _edited_resume(application):
    """A version the person saved after the one this application last used."""
    current = application.resume_version
    if current is None:
        return None
    latest = current.resume.versions.first()
    return latest if latest.number > current.number else (current if current.meta.get("edited") else None)


def _edited_letter(application):
    letter = CoverLetter.objects.filter(candidate=application.candidate, job=application.job).first()
    return letter if letter and letter.meta.get("source") == "user_edited" else None


def _tailor(application, evidence, actor, template):
    candidate, job = application.candidate, application.job
    page = {"page_size": "Letter" if job.country in ("US", "CA") else "A4"}
    content, report = optimise(from_profile(candidate, template), job.analysis, candidate, template, page)
    resume = create_resume(candidate, f"{job.title} — {job.company}"[:160], template, content=content, job=job, user=actor)
    resume.settings.update(page)
    resume.save(update_fields=["settings"])
    meta = {"job_version": job.version, "ai": report["ai"], "optimiser_changes": report["improvements"]}
    return save_version(resume, user=actor, note="Tailored for job", meta=meta), report


def prepare(application: Application, actor=None, template: str = "ats_standard", regenerate: bool = False) -> Application:
    """Build the whole package, then either queue it or ask for review.

    Documents the person has edited are kept unless they ask for them to be regenerated.
    """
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
    version = None if regenerate else _edited_resume(application)
    letter = None if regenerate else _edited_letter(application)
    edited_resume, edited_letter = version is not None, letter is not None
    problems: list[str] = []
    if version is None:
        version, report = _tailor(application, evidence, actor, template)
        result = report["result"]
    else:
        # The person's wording is theirs to assert; it is checked so that it cannot be sent without them seeing this.
        result = assess(ResumeContent.model_validate(version.content), job.analysis, candidate, version.template, version.settings)
        problems += result["integrity_problems"]
        version.meta = {**version.meta, "edited": True}
        version.save(update_fields=["meta"])
        report = {"original_score": result["overall"], "optimised_score": result["overall"], "comparison": []}
        report |= {"improvements": ["Kept your edited resume"], "keywords_added": [], "rejected": [], "ai": {}}
        report["missing_qualifications"] = [m["term"] for m in matching.compute(candidate, job, evidence)["missing_requirements"]]
    transition(application, "ATS_VALIDATING", "prepare", actor)
    export = export_version(version, "pdf")
    ATSAssessment.objects.create(
        candidate=candidate, resume_version=version, job=job, overall=result["overall"], result=result, scoring_version=result["version"]
    )
    if letter is None:
        letter = cover_letters.create(candidate, job)
    else:
        template_text = "\n\n".join(cover_letters.draft(candidate, job, letter.style, evidence=evidence))
        unsupported = cover_letters.check_text(letter.text, template_text, candidate, job, evidence)
        problems += [f"Your edited cover letter: {p}" for p in unsupported]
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
    application.report |= {"edited_resume": edited_resume, "edited_letter": edited_letter}
    application.save()
    transition(application, "PACKAGE_READY", "prepare", actor)
    reasons = hard_blocks(application) + automation_reasons(application) + result["blocking"]
    reasons += problems if edited_resume or edited_letter else result["integrity_problems"]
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

    transition(application, "QUEUED", "queue", actor)
    pk = str(application.pk)
    transaction.on_commit(lambda: _dispatch(pk))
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


def _dispatch(application_id: str) -> None:
    """Hand a queued application to the submission worker. If the broker is down, reconcile_stuck sends it later."""
    from .tasks import submit_application

    try:
        submit_application.delay(application_id)
    except Exception:
        logger.warning("Could not queue application %s; it stays QUEUED and will be sent again", application_id, exc_info=True)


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
    route = route_for(job)
    url = route.url
    if route.method == "email" and email_application.account_for(candidate):
        return _submit_email(application)
    if route.method != "automated_form":
        _to_review(application, f"Manual hand-off ({route.platform}): apply yourself. {route.why}")
        application.adapter = "manual_handoff"
        application.save(update_fields=["adapter", "updated_at"])
        return "handoff"

    documents = {d.kind: d for d in application.documents.all()}
    policy = policy_for(candidate)
    plan = Plan(
        url=url,
        fields=_profile_fields(candidate),
        dry_run=policy.dry_run,
        resume_path="",
        cover_letter_path="",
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
    kinds = [k for k in ("resume", "cover_letter") if k in documents]
    with local_copies([(documents[k].path, documents[k].filename) for k in kinds]) as copies:
        for kind, path in zip(kinds, copies, strict=True):
            setattr(plan, f"{kind}_path", path)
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


def _submit_email(application: Application) -> str:
    candidate = application.candidate
    view = email_application.preview(application)
    blocks = view["problems"] if view else ["The vacancy no longer asks for applications by email"]
    if view and not application.approved_by_id:
        blocks = blocks + email_application.unattended_blocks(view)
    if blocks:
        _to_review(application, "; ".join(blocks), blocks)
        return "blocked"
    account = email_application.account_for(candidate)
    if view is None or account is None:  # both are already reported as blocks above
        return "blocked"
    message = email_application.build(account, candidate, view)
    dry_run = policy_for(candidate).dry_run
    attempt = ApplicationAttempt.objects.create(application=application, adapter="email", dry_run=dry_run)
    application.adapter = "email"
    application.save(update_fields=["adapter", "updated_at"])
    record = EmailApplication(
        application=application,
        recipient=view["recipient"],
        subject=view["subject"],
        message_id=message["Message-ID"],
        status="dry_run" if dry_run else "queued",
        attachments=[name for _, name, _ in view["attachments_data"]],
    )

    def finish(status: str, detail: str):
        attempt.outcome, attempt.log = status, [detail]
        attempt.save()
        record.status, record.detail = status, detail[:200]
        record.save()
        SubmissionEvidence.objects.create(
            application=application, kind=f"email_{status}", text=f"{detail}. To {record.recipient}; Message-ID {record.message_id}"
        )

    if dry_run:
        finish("dry_run", "Dry run: the message was built and not sent")
        _to_review(application, "Dry run: the email was prepared and not sent. Turn dry run off to send it.")
        return "dry_run"

    # The last check, immediately before sending: approval, limits and switches may have changed while queued.
    fresh = Application.objects.select_related("candidate", "job").get(pk=application.pk)
    if fresh.state != "PREPARING":
        return f"skipped: {fresh.state}"
    blocks = hard_blocks(fresh) + (email_application.preview(fresh) or {"problems": ["Instructions changed"]})["problems"]
    if not fresh.approved_by_id:
        blocks += automation_reasons(fresh)
    if blocks:
        _to_review(application, "; ".join(blocks), blocks)
        return "blocked"
    transition(application, "READY_TO_SUBMIT", "email")
    transition(application, "SUBMITTING", "email")
    record.save()  # recorded before sending, so a crash from here on leaves a trace
    try:
        detail = mail_transport.send(account, message)
    except mail_transport.NotSent as exc:
        finish("failed", str(exc))
        application.review_reasons = [str(exc)]
        application.save(update_fields=["review_reasons", "updated_at"])
        transition(application, "SUBMISSION_FAILED", "email", reason=str(exc))
        notifications.submission_problem(application, str(exc))
        return "failed"
    except Exception as exc:  # anything else may have happened after the server took the message
        reason = str(exc) if isinstance(exc, mail_transport.Unknown) else f"Unexpected error while sending ({type(exc).__name__})"
        logger.warning("email application %s has an unknown outcome: %s", application.pk, reason)
        finish("unknown", reason)
        transition(application, "SUBMISSION_UNCERTAIN", "email", reason=reason)
        notifications.submission_problem(application, reason)
        return "uncertain"
    finish("accepted", detail[0].upper() + detail[1:])
    application.submitted_at, application.review_reasons = timezone.now(), []
    application.save(update_fields=["submitted_at", "review_reasons", "updated_at"])
    transition(application, "EMAIL_SENT", "email", evidence={"message_id": record.message_id})
    notifications.application_submitted(application)
    return "sent"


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


EVIDENCE_TYPES = {"png": b"\x89PNG", "jpg": b"\xff\xd8\xff", "pdf": b"%PDF-"}


def record_manual_submission(application: Application, user, reference: str = "", note: str = "", proof: bytes = b""):
    """The person applied themselves. What they attach is stored as their report, not as verified confirmation."""
    if application.state != "REVIEW_REQUIRED":
        raise ApplicationError("Only applications awaiting review can be marked as submitted")
    path = ""
    if proof:
        extension = next((ext for ext, magic in EVIDENCE_TYPES.items() if proof.startswith(magic)), "")
        if not extension or len(proof) > 5 * 1024 * 1024:
            raise ApplicationError("Attach a PNG, JPEG or PDF of at most 5 MB")
        path = save_private(f"evidence/{application.pk}", extension, proof)[0]
    application.submitted_at, application.confirmation_reference, application.adapter = timezone.now(), reference[:200], "manual_handoff"
    application.review_reasons = []
    application.save()
    text = f"Reported by {user.email}" + (f": {note[:1000]}" if note.strip() else "")
    SubmissionEvidence.objects.create(application=application, kind="user_reported", text=text, screenshot_path=path)
    transition(application, "SUBMITTED_CONFIRMED", "user_reported", user)
    notifications.application_submitted(application)
    return transition(application, "AWAITING_RESPONSE", "user_reported", user)


def requeue_waiting(minutes: int = 15) -> int:
    """Send QUEUED applications to the worker again. Safe: submit() lets only one caller claim each."""
    cutoff = timezone.now() - dt.timedelta(minutes=minutes)
    waiting = Application.objects.filter(state="QUEUED").exclude(transitions__created_at__gte=cutoff)
    for pk in waiting.values_list("pk", flat=True):
        _dispatch(str(pk))
    return len(waiting)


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


def auto_prepare(candidate) -> int:
    """Prepare packages for qualifying vacancies, for candidates who switched that on. Submission gates still apply."""
    policy = policy_for(candidate)
    if not policy.auto_prepare or policy.mode == ApplicationPolicy.Mode.MANUAL or candidate.kill_switch or global_kill_switch():
        return 0
    today = candidate.applications.filter(created_at__gt=timezone.now() - dt.timedelta(days=1)).count()
    eligible = {"ELIGIBLE"} if policy.require_verified_eligibility else {"ELIGIBLE", "LIKELY_ELIGIBLE"}
    matches = (
        JobMatch.objects.filter(candidate=candidate, eligibility__in=eligible, score__gte=policy.min_match_score)
        .filter(job__status="open", job__excluded=False, job__risk_status="LOW_RISK")
        .exclude(job__applications__candidate=candidate)
        .select_related("job")
        .order_by("-score")[: max(0, policy.max_per_day - today)]
    )
    prepared = 0
    for match in matches:
        try:
            prepare(create_application(candidate, match.job))
            prepared += 1
        except ApplicationError:
            continue
        except Exception:
            log.exception("automatic preparation failed for job %s", match.job_id)
    return prepared
