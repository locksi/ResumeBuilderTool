import difflib
import hashlib

from django.db import transaction

from apps.core.storage import save_private

from . import changes as change_list
from .builder import from_profile
from .models import ChangeProposal, Resume, ResumeExport, ResumeVersion
from .render import fit_to_pages, render, validate_export
from .schema import ResumeContent
from .templates_catalog import clean_settings, default_settings


def create_resume(
    candidate, name: str, template: str = "ats_standard", content: ResumeContent | None = None, job=None, user=None
) -> Resume:
    content = content or from_profile(candidate, template)
    resume = Resume.objects.create(
        candidate=candidate,
        name=name,
        template=template,
        job=job,
        settings=default_settings(candidate.country),
        draft=content.model_dump(),
    )
    save_version(resume, user=user, note="Initial version")
    return resume


@transaction.atomic
def save_version(resume: Resume, user=None, note: str = "", meta: dict | None = None) -> ResumeVersion:
    Resume.objects.select_for_update().get(pk=resume.pk)
    content = ResumeContent.model_validate(resume.draft)
    last = resume.versions.first()
    return ResumeVersion.objects.create(
        resume=resume,
        number=(last.number + 1) if last else 1,
        content=content.model_dump(),
        template=resume.template,
        settings=clean_settings(resume.settings),
        profile_version=resume.candidate.profile_version,
        checksum=hashlib.sha256(content.model_dump_json().encode()).hexdigest(),
        note=note[:200],
        meta=meta or {},
        created_by=user,
    )


def restore_version(version: ResumeVersion, user=None) -> ResumeVersion:
    resume = version.resume
    resume.draft, resume.template, resume.settings = version.content, version.template, version.settings
    resume.save()
    return save_version(resume, user=user, note=f"Restored version {version.number}")


def diff_versions(old: ResumeVersion, new: ResumeVersion) -> list[str]:
    a = ResumeContent.model_validate(old.content).plain_text().splitlines()
    b = ResumeContent.model_validate(new.content).plain_text().splitlines()
    return list(difflib.unified_diff(a, b, f"version {old.number}", f"version {new.number}", lineterm=""))


def export_version(version: ResumeVersion, fmt: str) -> ResumeExport:
    """Render once per (version, format); the stored file is what gets downloaded and submitted."""
    existing = version.exports.filter(format=fmt).first()
    if existing:
        return existing
    content = ResumeContent.model_validate(version.content)
    layout = clean_settings(version.settings)
    content, trimmed = fit_to_pages(content, version.template, layout)
    data = render(content, fmt, version.template, layout)
    path, digest = save_private(f"exports/{version.resume.candidate_id}", fmt, data)
    return ResumeExport.objects.create(
        version=version, format=fmt, path=path, sha256=digest, validation={**validate_export(content, fmt, data), "trimmed": trimmed}
    )


def propose(resume: Resume, job, use_ai: bool = True) -> ChangeProposal:
    """Optimise against a vacancy without changing the resume; the candidate decides what to keep."""
    from apps.ats_engine.optimizer import optimise

    base = ResumeContent.model_validate(resume.draft)
    best, report = optimise(base, job.analysis, resume.candidate, resume.template, resume.settings, use_ai=use_ai)
    refused = [
        {"before": item.get("original", ""), "after": item.get("proposal", ""), "reasons": item["reason"]}
        for item in report["ai"].get("bullets_rejected", [])
        if item.get("proposal")
    ]
    refused += [{"before": "", "after": item["change"], "reasons": item["reason"]} for item in report["rejected"]]
    resume.proposals.filter(status="open").update(status="discarded")
    return ChangeProposal.objects.create(
        resume=resume,
        job=job,
        base=base.model_dump(),
        changes=change_list.diff(base, best, job.analysis, resume.candidate),
        rejected=refused,
    )


@transaction.atomic
def apply_proposal(proposal: ChangeProposal, accepted: set[str], user=None) -> ResumeVersion | None:
    """Save a version containing exactly the accepted changes; None when nothing was accepted."""
    proposal = ChangeProposal.objects.select_for_update().get(pk=proposal.pk)
    if proposal.status != "open":
        raise ValueError("These suggestions have already been decided")
    resume = proposal.resume
    if ResumeContent.model_validate(resume.draft).model_dump() != proposal.base:
        raise ValueError("The resume has changed since these suggestions were made. Ask for new ones.")
    known = {c["id"] for c in proposal.changes if not c["problems"]}
    proposal.accepted = sorted(accepted & known)
    proposal.status = "applied" if proposal.accepted else "discarded"
    proposal.save()
    if not proposal.accepted:
        return None
    resume.draft = change_list.apply(ResumeContent.model_validate(proposal.base), proposal.changes, set(proposal.accepted)).model_dump()
    resume.save()
    decided = {"accepted": len(proposal.accepted), "declined": len(proposal.changes) - len(proposal.accepted)}
    return save_version(resume, user=user, note="Approved changes", meta={"proposal": str(proposal.pk), **decided})
