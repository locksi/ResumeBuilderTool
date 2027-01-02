from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from pgvector.django import CosineDistance

from apps.accounts.services import current_organization
from apps.ai_engine import assist, gateway
from apps.ai_engine import config as ai_config
from apps.analytics.preparation import interview_pack, skill_gaps
from apps.applications import cover_letters
from apps.applications.models import CoverLetter
from apps.ats_engine.job_analysis import REGIONS
from apps.core.net import UnsafeURL
from apps.jobs import currency, eligibility, ingest, matching, ranking, search
from apps.jobs.models import Job, JobMatch, JobSource, SavedSearch
from apps.jobs.sources import ATTRIBUTION, RawJob, SourceError, fetch_url

from .common import candidates_for, get_candidate, paginate, rate_limited, require_write_role
from .forms import PasteJobForm, SavedSearchForm, SourceForm

MARKETS = {"jamaica": ["JM"], "canada": ["CA"], "caribbean": sorted(REGIONS["CARIBBEAN"])}


def jobs_for(request):
    """Vacancies are shared by everyone in the workspace."""
    return Job.objects.filter(organization__memberships__user=request.user).distinct()


def get_job(request, pk) -> Job:
    return get_object_or_404(jobs_for(request), pk=pk)


@login_required
def job_list(request):
    jobs = jobs_for(request).select_related("source")
    q = request.GET.get("q", "").strip()
    if q:
        jobs = jobs.filter(Q(title__icontains=q) | Q(company__icontains=q) | Q(location__icontains=q))
    if request.GET.get("remote"):
        jobs = jobs.filter(is_remote=True)
    if request.GET.get("saved"):
        jobs = jobs.filter(saved=True)
    jobs = jobs.filter(status=request.GET.get("status") or "open")
    market = request.GET.get("market", "")
    if market in MARKETS:
        jobs = jobs.filter(country__in=MARKETS[market])
    if origin := request.GET.get("origin", ""):
        jobs = jobs.filter(origin=origin)
    candidates = list(candidates_for(request))
    open_to = next((c for c in candidates if str(c.pk) == request.GET.get("open_to")), None)
    if open_to:
        jobs = jobs.filter(matches__candidate=open_to).exclude(matches__candidate=open_to, matches__eligibility=eligibility.INELIGIBLE)
    sort = {"title": "title", "company": "company", "new": "-created_at"}.get(request.GET.get("sort"), "-created_at")
    return render(
        request,
        "web/job_list.html",
        {
            "page": paginate(request, jobs.order_by(sort)),
            "q": q,
            "candidates": candidates,
            "origins": jobs_for(request).order_by("origin").values_list("origin", flat=True).distinct(),
            "rates": currency.table(),
            "sources": JobSource.objects.filter(organization__memberships__user=request.user),
            "source_form": SourceForm(),
            "paste_form": PasteJobForm(),
        },
    )


@login_required
@require_POST
def job_import(request):
    require_write_role(request)
    org = current_organization(request.user)
    try:
        if url := request.POST.get("import_url", "").strip():
            if rate_limited(f"import:{request.user.pk}", 30):
                raise SourceError("Too many URL imports; try again later")
            job, outcome = ingest.upsert(org, fetch_url(url), origin="url")
        else:
            form = PasteJobForm(request.POST)
            if not form.is_valid():
                raise SourceError("Title and description are required")
            d = form.cleaned_data
            job, outcome = ingest.upsert(
                org,
                RawJob(
                    external_id="",
                    title=d["title"],
                    company=d["company"],
                    location=d["location"],
                    description=d["description"],
                    url=d["url"],
                    apply_url=d["url"],
                ),
                origin="paste",
            )
    except (SourceError, UnsafeURL) as exc:
        messages.error(request, str(exc))
        return redirect("jobs")
    if outcome == "duplicate":
        messages.info(request, "This vacancy is already saved.")
    return redirect("job", job.pk)


@login_required
@require_POST
def source_add(request):
    require_write_role(request)
    form = SourceForm(request.POST)
    if form.is_valid():
        JobSource.objects.update_or_create(
            organization=current_organization(request.user),
            kind=form.cleaned_data["kind"],
            identifier=form.cleaned_data["identifier"],
            defaults={k: form.cleaned_data[k] for k in ("company_name", "interval_hours", "enabled", "kill_switch")},
        )
    else:
        messages.error(request, "Invalid source.")
    return redirect("jobs")


@login_required
@require_POST
def source_action(request, pk):
    require_write_role(request)
    source = get_object_or_404(JobSource.objects.filter(organization__memberships__user=request.user).distinct(), pk=pk)
    action = request.POST.get("action")
    if action == "sync":
        try:
            counts = ingest.sync_source(source)
            for candidate in candidates_for(request, write=True).filter(organization=source.organization):
                matching.match_all(candidate)
            messages.success(request, f"Synced: {counts}")
        except SourceError as exc:
            messages.error(request, str(exc))
    elif action == "toggle_kill":
        source.kill_switch = not source.kill_switch
        source.save(update_fields=["kill_switch", "updated_at"])
    elif action == "delete":
        source.delete()
    return redirect("jobs")


@login_required
def job_detail(request, pk):
    job = get_job(request, pk)
    candidates = candidates_for(request).filter(organization=job.organization)
    matches = [matching.match(c, job) for c in candidates[:20]]
    similar = Job.objects.filter(organization=job.organization, status="open").exclude(pk=job.pk).exclude(embedding=None)
    similar = similar.order_by(CosineDistance("embedding", job.embedding))[:5] if job.embedding is not None else []
    rates = currency.table()
    converted = []
    if job.salary_max:
        targets = {c.preference.salary_currency for c in candidates[:20] if hasattr(c, "preference")}
        for code in sorted(targets - {job.salary_currency}):
            low, high = (currency.convert(v, job.salary_currency, code, rates) for v in (job.salary_min, job.salary_max))
            if low is not None:
                converted.append({"currency": code, "min": low, "max": high})
    return render(
        request,
        "web/job_detail.html",
        {
            "job": job,
            "matches": matches,
            "similar": similar,
            "converted": converted,
            "rates": rates,
            "rates_credit": currency.ATTRIBUTION,
            "source_credit": ATTRIBUTION.get(job.origin, ""),
        },
    )


def _suggest_requirements(request, job) -> None:
    if rate_limited(f"ai-suggest:{request.user.pk}", 20):
        messages.error(request, "Too many model requests; wait a few minutes.")
        return
    try:
        result = assist.missed_requirements(job)
    except gateway.AIError as exc:
        messages.error(request, str(exc))
        return
    if result["meta"]["simulated"]:
        messages.info(request, "No AI model is configured, so nothing was read. Choose a local model in AI settings.")
    elif result["phrases"]:
        messages.info(request, f"The model also noticed (not scored; check them yourself): {', '.join(result['phrases'])}")
    else:
        messages.info(request, "The model found nothing beyond what is listed.")


@login_required
@require_POST
def job_action(request, pk):
    require_write_role(request)
    job = get_job(request, pk)
    action = request.POST.get("action")
    if action == "suggest":
        _suggest_requirements(request, job)
        return redirect("job", pk)
    if action in ("save", "unsave"):
        job.saved = action == "save"
    elif action in ("exclude", "include"):
        job.excluded = action == "exclude"
    job.save()
    return redirect("job", pk)


@login_required
def recommended(request):
    candidates = candidates_for(request)
    matches = JobMatch.objects.filter(candidate__in=candidates, job__status="open", job__excluded=False).select_related("job", "candidate")
    if request.GET.get("candidate"):
        matches = matches.filter(candidate_id=request.GET["candidate"])
    if not request.GET.get("all"):
        matches = matches.exclude(action="skip")
    chosen = next((c for c in candidates if str(c.pk) == request.GET.get("candidate")), None)
    by_relevance = request.GET.get("sort") == "relevance"
    if by_relevance and chosen:
        matches = ranking.order_matches(chosen, list(matches[:500]))
    return render(
        request,
        "web/recommended.html",
        {"page": paginate(request, matches), "candidates": candidates, "chosen": chosen, "by_relevance": by_relevance},
    )


@login_required
@require_POST
def rematch(request, pk):
    candidate = get_candidate(request, pk)
    messages.success(request, f"Matched {matching.match_all(candidate)} open jobs.")
    return redirect("recommended")


@login_required
def interview(request, pk, job):
    candidate = get_candidate(request, pk)
    record = get_job(request, job)
    if record.organization_id != candidate.organization_id:
        return redirect("jobs")
    suggested = None
    if request.method == "POST":
        try:
            suggested = assist.interview_questions(candidate, record)
        except gateway.AIError as exc:
            messages.error(request, str(exc))
    return render(
        request,
        "web/interview.html",
        {
            "c": candidate,
            "job": record,
            "pack": interview_pack(candidate, record),
            "suggested": suggested,
            "ai": ai_config.describe("interview_questions"),
        },
    )


@login_required
def preparation(request):
    candidates = candidates_for(request)
    rows = [(c, skill_gaps(c), c.matches.select_related("job")[:5]) for c in candidates[:20]]
    return render(request, "web/preparation.html", {"rows": rows})


@login_required
def letter_list(request):
    letters = CoverLetter.objects.filter(candidate__in=candidates_for(request)).select_related("job", "candidate").order_by("-created_at")
    return render(request, "web/letter_list.html", {"page": paginate(request, letters)})


@login_required
def letter_detail(request, pk):
    letter = get_object_or_404(CoverLetter.objects.filter(candidate__in=candidates_for(request)), pk=pk)
    candidate = get_candidate(request, letter.candidate_id)
    if request.method == "POST":
        style = request.POST.get("style", letter.style)
        if request.POST.get("regenerate"):
            new = cover_letters.create(
                candidate, letter.job, style, request.POST.get("motivation", ""), use_ai=bool(request.POST.get("use_ai"))
            )
        else:
            new = CoverLetter.objects.create(
                candidate=candidate,
                job=letter.job,
                style=letter.style,
                number=CoverLetter.objects.filter(candidate=candidate, job=letter.job).first().number + 1,
                text=request.POST.get("text", "").strip(),
                meta={"source": "user_edited"},
            )
        messages.success(request, "Saved a new version. Prepare the application again to attach it.")
        return redirect("letter", new.pk)
    return render(request, "web/letter.html", {"letter": letter, "styles": cover_letters.STYLES, "ai": ai_config.describe("cover_letter")})


@login_required
def letter_export(request, pk, fmt):
    letter = get_object_or_404(CoverLetter.objects.filter(candidate__in=candidates_for(request)), pk=pk)
    if fmt not in ("pdf", "docx", "txt"):
        return redirect("letter", pk)
    types = {
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "txt": "text/plain",
    }
    response = HttpResponse(cover_letters.render(letter, fmt), content_type=types[fmt])
    response["Content-Disposition"] = f'attachment; filename="cover_letter.{fmt}"'
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
def searches(request):
    candidates = candidates_for(request)
    if request.method == "POST":
        candidate = get_candidate(request, request.POST.get("candidate"))  # enforces write access
        form = SavedSearchForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            defaults = {k: data[k] for k in ("preset", "titles", "min_salary")}
            defaults["salary_currency"] = data["salary_currency"].upper()
            saved, _ = SavedSearch.objects.update_or_create(candidate=candidate, name=data["name"], defaults=defaults)
            return redirect("search", saved.pk)
    else:
        form = SavedSearchForm()
    return render(
        request,
        "web/searches.html",
        {
            "form": form,
            "candidates": candidates,
            "searches": SavedSearch.objects.filter(candidate__in=candidates).select_related("candidate"),
        },
    )


@login_required
def search_results(request, pk):
    saved = get_object_or_404(SavedSearch.objects.filter(candidate__in=candidates_for(request)), pk=pk)
    if request.method == "POST":
        get_candidate(request, saved.candidate_id)
        saved.delete()
        return redirect("searches")
    found = search.run(saved)
    groups = [{"key": key, "label": label, "rows": found[key]} for key, label in search.CATEGORIES]
    return render(request, "web/search_results.html", {"saved": saved, "groups": groups, "rates": currency.table()})
