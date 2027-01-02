from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from apps.ai_engine import assist, gateway
from apps.ai_engine import config as ai_config
from apps.ats_engine import provenance
from apps.ats_engine.document_checks import check_docx, check_pdf, parsing_score
from apps.ats_engine.integrity import check
from apps.ats_engine.job_analysis import analyze_job
from apps.ats_engine.models import ATSAssessment
from apps.ats_engine.optimizer import ai_rewrite, assess, optimise
from apps.ats_engine.scoring import score
from apps.candidates.services import union_years
from apps.documents.files import InvalidDocument, validate_upload
from apps.documents.parsing import parse_resume
from apps.jobs.models import Job
from apps.resumes import services
from apps.resumes.builder import from_profile
from apps.resumes.models import ChangeProposal, Resume, ResumeVersion
from apps.resumes.render import FORMATS, render_html
from apps.resumes.schema import Header, Item, ResumeContent, Section
from apps.resumes.templates_catalog import FONTS, PAGE_SIZES, TEMPLATES, clean_settings

from .common import candidates_for, download, get_candidate
from .templatetags.ui import ai_source


def _resume(request, pk) -> Resume:
    resume = get_object_or_404(Resume.objects.filter(candidate__in=candidates_for(request)), pk=pk)
    get_candidate(request, resume.candidate_id)  # enforces write access on POST
    return resume


@login_required
def resume_library(request):
    resumes = Resume.objects.filter(candidate__in=candidates_for(request)).select_related("candidate")
    return render(
        request, "web/resume_library.html", {"resumes": resumes, "candidates": candidates_for(request, write=True), "templates": TEMPLATES}
    )


@login_required
@require_POST
def resume_create(request):
    candidate = get_candidate(request, request.POST.get("candidate"))
    template = request.POST.get("template") if request.POST.get("template") in TEMPLATES else "ats_standard"
    content = None
    if request.POST.get("blank"):
        content = ResumeContent(header=Header(name=candidate.full_name, email=candidate.email, phone=candidate.phone))
    resume = services.create_resume(
        candidate, request.POST.get("name", "").strip() or f"{candidate.full_name} resume", template, content=content, user=request.user
    )
    return redirect("resume", resume.pk)


@login_required
def resume_edit(request, pk):
    resume = _resume(request, pk)
    content = ResumeContent.model_validate(resume.draft)
    return render(
        request,
        "web/resume_edit.html",
        {
            "resume": resume,
            "content": content,
            "templates": TEMPLATES,
            "fonts": FONTS,
            "page_sizes": PAGE_SIZES,
            "settings": clean_settings(resume.settings),
            "versions": resume.versions.all(),
            "jobs": Job.objects.filter(organization_id=resume.candidate.organization_id, status="open")[:200],
            "proposal": resume.proposals.filter(status="open").first(),
            "problems": check(content, resume.candidate),
            "ai_bullets": ai_config.describe("rewrite_bullets"),
            "ai_summary": ai_config.describe("professional_summary"),
        },
    )


def _apply_form(content: ResumeContent, data) -> ResumeContent:
    new = content.model_copy(deep=True)
    new.header.headline = data.get("headline", new.header.headline)[:160]
    for s_index, section in enumerate(new.sections):
        prefix = f"s{s_index}"
        section.title = data.get(f"{prefix}_title", section.title)[:80] or section.title
        if f"{prefix}_text" in data:
            section.text = data[f"{prefix}_text"].strip()
        if f"{prefix}_keywords" in data:
            section.keywords = [k.strip() for k in data[f"{prefix}_keywords"].split(",") if k.strip()]
        for i_index, item in enumerate(section.items):
            if f"{prefix}i{i_index}_bullets" in data:
                item.bullets = [b.strip() for b in data[f"{prefix}i{i_index}_bullets"].splitlines() if b.strip()]
    return new


@login_required
@require_POST
def resume_autosave(request, pk):
    resume = _resume(request, pk)
    content = _apply_form(ResumeContent.model_validate(resume.draft), request.POST)
    resume.draft = content.model_dump()
    resume.template = request.POST.get("template") if request.POST.get("template") in TEMPLATES else resume.template
    resume.settings = clean_settings(request.POST)
    resume.save()
    problems = check(content, resume.candidate)
    return render(request, "web/_saved.html", {"problems": problems, "resume": resume})


def _ai_action(request, resume, content: ResumeContent, action: str):
    """Apply AI wording that passes the fact checks, as a new version labelled with its source."""
    try:
        if action == "ai_bullets":
            new, meta = ai_rewrite(content, resume.candidate)
            if not meta:
                messages.info(request, "There are no experience bullets to reword.")
            else:
                rejected = len(meta["bullets_rejected"])
                summary = f"{meta['bullets_changed']} bullet(s) reworded, {rejected} suggestion(s) rejected by the fact check"
                messages.success(request, f"{ai_source(meta)}: {summary}.")
        else:
            new, meta = assist.draft_summary(content, resume.candidate)
            if meta["accepted"]:
                messages.success(request, f"{ai_source(meta)}: summary replaced.")
            else:
                messages.error(request, f"{ai_source(meta)}: the suggestion was rejected ({'; '.join(meta['problems'])}).")
    except gateway.AIError as exc:
        messages.error(request, str(exc))
        return redirect("resume", resume.pk)
    resume.draft = new.model_dump()
    resume.save()
    if new != content:
        services.save_version(resume, user=request.user, note="AI wording", meta={"ai": meta})
    return redirect("resume", resume.pk)


@login_required
@require_POST
def resume_action(request, pk, action):
    resume = _resume(request, pk)
    content = _apply_form(ResumeContent.model_validate(resume.draft), request.POST)
    index = int(request.POST.get("index", -1)) if request.POST.get("index", "").isdigit() else -1
    if action in ("up", "down") and 0 <= index < len(content.sections):
        other = index + (-1 if action == "up" else 1)
        if 0 <= other < len(content.sections):
            content.sections[index], content.sections[other] = content.sections[other], content.sections[index]
    elif action == "remove" and 0 <= index < len(content.sections):
        content.sections.pop(index)
    elif action == "add" and request.POST.get("new_title", "").strip():
        title = request.POST["new_title"].strip()[:80]
        content.sections.append(Section(type="custom", title=title, items=[Item(bullets=["Describe this entry"])]))
    elif action == "reset":
        content = from_profile(resume.candidate, resume.template)
    elif action in ("ai_bullets", "ai_summary"):
        return _ai_action(request, resume, content, action)
    elif action != "save":
        raise Http404
    resume.draft = content.model_dump()
    resume.save()
    if action == "save":
        version = services.save_version(resume, user=request.user, note=request.POST.get("note", ""))
        messages.success(request, f"Saved version {version.number}.")
    return redirect("resume", pk)


@login_required
@xframe_options_sameorigin
def resume_preview(request, pk):
    resume = _resume(request, pk)
    html = render_html(ResumeContent.model_validate(resume.draft), resume.template, clean_settings(resume.settings))
    response = HttpResponse(html)
    response["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'self'"
    return response


def _version(request, pk) -> ResumeVersion:
    version = get_object_or_404(ResumeVersion.objects.filter(resume__candidate__in=candidates_for(request)), pk=pk)
    get_candidate(request, version.resume.candidate_id)
    return version


@login_required
def version_export(request, pk, fmt):
    version = _version(request, pk)
    if fmt not in FORMATS:
        raise Http404
    export = services.export_version(version, fmt)
    name = f"{version.resume.candidate.full_name}_v{version.number}.{fmt}".replace(" ", "_")
    return download(export.path, name, FORMATS[fmt])


@login_required
def version_compare(request, pk):
    version = _version(request, pk)
    other = get_object_or_404(version.resume.versions, number=request.GET.get("against") or max(version.number - 1, 1))
    return render(
        request, "web/version_compare.html", {"version": version, "other": other, "lines": services.diff_versions(other, version)}
    )


@login_required
@require_POST
def version_restore(request, pk):
    version = _version(request, pk)
    services.restore_version(version, request.user)
    messages.success(request, f"Restored version {version.number} as a new version.")
    return redirect("resume", version.resume_id)


@login_required
def ats_analyzer(request):
    """Analyse a saved version or an uploaded file against a job description."""
    candidates = candidates_for(request)
    versions = ResumeVersion.objects.filter(resume__candidate__in=candidates).select_related("resume__candidate")[:100]
    jobs = Job.objects.filter(
        Q(organization_id__in=candidates.values("organization_id")) | Q(organization__memberships__user=request.user)
    ).distinct()
    context = {"versions": versions, "jobs": jobs[:200], "result": None}
    if request.method == "POST":
        job = jobs.filter(pk=request.POST["job"]).first() if request.POST.get("job") else None
        analysis = job.analysis if job else analyze_job(request.POST.get("title", "Vacancy"), request.POST.get("description", ""))
        if not analysis["requirements"] and not analysis["responsibilities"]:
            messages.error(request, "Choose a job or paste a description with recognisable requirements.")
        elif upload := request.FILES.get("file"):
            try:
                data = upload.read()
                extension, _ = validate_upload(upload.name, data)
                if extension not in ("pdf", "docx"):
                    raise InvalidDocument("Upload a PDF or DOCX for analysis.")
                issues, text = (check_pdf if extension == "pdf" else check_docx)(data)
                parsed = parse_resume(text)
                content = ResumeContent(
                    header=Header(name=parsed["contact"]["full_name"] or "Unknown", email=parsed["contact"]["email"]),
                    sections=[
                        Section(type="summary", title="Summary", text=parsed["summary"]),
                        Section(type="skills", title="Skills", keywords=[s["name"] for s in parsed["skills"]]),
                        Section(
                            type="experience",
                            title="Experience",
                            items=[Item(title=e["title"], subtitle=e["employer"], bullets=e["bullets"]) for e in parsed["employment"]],
                        ),
                        Section(type="custom", title="Full text", text=text[:20000]),
                    ],
                )
                years = union_years(
                    [
                        (date.fromisoformat(e["start_date"]), date.fromisoformat(e["end_date"]) if e["end_date"] else timezone.localdate())
                        for e in parsed["employment"]
                        if e["start_date"]
                    ]
                )
                context["result"] = score(content, analysis, issues, years, None)
                context["result"]["parsing_only_score"] = parsing_score(issues)
                context["note"] = "Uploaded file: experience and education are read from the file and not verified."
            except InvalidDocument as exc:
                messages.error(request, str(exc))
        elif request.POST.get("version"):
            version = _version_for_analysis(request, request.POST["version"])
            content = ResumeContent.model_validate(version.content)
            candidate = version.resume.candidate
            if request.POST.get("optimise") and candidates_for(request, write=True).filter(pk=candidate.pk).exists() and job:
                best, report = optimise(content, analysis, candidate, version.template, version.settings)
                resume = version.resume
                resume.draft = best.model_dump()
                resume.save()
                saved = services.save_version(resume, user=request.user, note="ATS optimisation")
                context.update(report=report, saved=saved, result=report["result"])
            else:
                context["result"] = assess(content, analysis, candidate, version.template, version.settings)
            result = context["result"]
            ATSAssessment.objects.create(
                candidate=candidate,
                resume_version=version,
                job=job,
                overall=result["overall"],
                result=result,
                scoring_version=result["version"],
            )
    return render(request, "web/ats.html", context)


def _version_for_analysis(request, pk):
    return get_object_or_404(ResumeVersion.objects.filter(resume__candidate__in=candidates_for(request)), pk=pk)


@login_required
@require_POST
def proposal_create(request, pk):
    resume = _resume(request, pk)
    job = get_object_or_404(Job, pk=request.POST.get("job") or None, organization_id=resume.candidate.organization_id)
    try:
        proposal = services.propose(resume, job, use_ai=bool(request.POST.get("ai")))
    except gateway.AIError as exc:
        messages.error(request, str(exc))
        return redirect("resume", pk)
    return redirect("proposal", proposal.pk)


def _proposal(request, pk) -> ChangeProposal:
    proposal = get_object_or_404(ChangeProposal.objects.filter(resume__candidate__in=candidates_for(request)), pk=pk)
    get_candidate(request, proposal.resume.candidate_id)  # enforces write access on POST
    return proposal


@login_required
def proposal_review(request, pk):
    proposal = _proposal(request, pk)
    if request.method == "POST":
        accepted = set(request.POST.getlist("accept"))
        try:
            version = services.apply_proposal(proposal, accepted, request.user)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"Saved version {version.number} with your choices." if version else "No changes were made.")
        return redirect("resume", proposal.resume_id)
    return render(
        request,
        "web/proposal.html",
        {"proposal": proposal, "claims": provenance.claims(ResumeContent.model_validate(proposal.base), proposal.resume.candidate)},
    )
