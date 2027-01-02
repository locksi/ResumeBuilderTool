"""The browser extension's API. It calls the same services as the web pages, so every safeguard applies."""

import base64
import datetime as dt
import hashlib
import secrets

from django.utils import timezone
from rest_framework import serializers
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.decorators import api_view, authentication_classes
from rest_framework.exceptions import AuthenticationFailed, NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.accounts.models import ExtensionToken
from apps.applications import engine, screening
from apps.applications.models import Application
from apps.ats_engine.integrity import Evidence
from apps.ats_engine.job_analysis import analyze_job
from apps.ats_engine.scoring import score
from apps.candidates.models import Candidate
from apps.core import audit
from apps.core.storage import read_private
from apps.jobs import ingest, matching
from apps.jobs.arrangement import classify
from apps.jobs.models import Job
from apps.jobs.raw import RawJob
from apps.resumes.schema import ResumeContent

PREFIX = "cpx_"
LIFETIME = dt.timedelta(days=90)


def issue_token(user, name: str) -> str:
    """Returned once; afterwards only its hash exists."""
    token = PREFIX + secrets.token_urlsafe(32)
    ExtensionToken.objects.create(user=user, name=name[:80] or "Browser", digest=_digest(token), expires_at=timezone.now() + LIFETIME)
    audit.record("extension.token_issued", actor=user)
    return token


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class ExtensionAuthentication(BaseAuthentication):
    """`Authorization: Extension <token>`. These tokens open these endpoints and nothing else."""

    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if not parts or parts[0].lower() != b"extension":
            return None
        found = (
            ExtensionToken.objects.select_related("user").filter(digest=_digest(parts[-1].decode(errors="ignore"))).first()
            if len(parts) == 2
            else None
        )
        if not found or found.revoked_at or found.expires_at < timezone.now() or not found.user.is_active:
            raise AuthenticationFailed("This extension is not connected. Create a new token in CareerPilot.")
        ExtensionToken.objects.filter(pk=found.pk).update(last_used_at=timezone.now())
        return found.user, found

    def authenticate_header(self, request):
        return "Extension"


def endpoint(methods):
    def wrap(view):
        return api_view(methods)(authentication_classes([ExtensionAuthentication])(view))

    return wrap


class Page(serializers.Serializer):
    candidate = serializers.UUIDField()
    url = serializers.CharField(max_length=600, required=False, allow_blank=True, default="")
    title = serializers.CharField(max_length=250)
    company = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    location = serializers.CharField(max_length=250, required=False, allow_blank=True, default="")
    description = serializers.CharField(max_length=40000)
    questions = serializers.ListField(child=serializers.CharField(max_length=500), required=False, max_length=40, default=list)


def _candidate(request, pk, write=False) -> Candidate:
    found = Candidate.objects.for_user(request.user, write=write).filter(pk=pk).first() if pk else None
    if not found:
        raise PermissionDenied("Candidate not found or not accessible")
    return found


def _validated(request) -> dict:
    page = Page(data=request.data)
    page.is_valid(raise_exception=True)
    return page.validated_data


def _previous(candidate, url: str, company: str, title: str) -> list[dict]:
    url = ingest.canonical_url(url)
    found = candidate.applications.select_related("job").filter(job__url=url) if url else Application.objects.none()
    if company:
        found = found | candidate.applications.select_related("job").filter(job__company__iexact=company, job__title__iexact=title)
    return [
        {"id": str(a.pk), "title": a.job.title, "company": a.job.company, "state": a.state, "when": a.updated_at.date().isoformat()}
        for a in found.distinct()[:5]
    ]


def _best_resume(candidate, analysis: dict, years: float) -> dict | None:
    rated = []
    for resume in candidate.resumes.all()[:10]:
        result = score(ResumeContent.model_validate(resume.draft), analysis, [], years, None)
        rated.append((result["overall"], resume))
    if not rated:
        return None
    overall, resume = max(rated, key=lambda r: r[0])
    return {"id": str(resume.pk), "name": resume.name, "ats_estimate": overall}


@endpoint(["GET"])
def me(request):
    candidates = Candidate.objects.for_user(request.user)
    return Response({"user": request.user.email, "candidates": [{"id": str(c.pk), "name": c.full_name} for c in candidates]})


@endpoint(["POST"])
def analyze(request):
    """Assess the vacancy on the open page. Nothing is stored."""
    data = _validated(request)
    candidate = _candidate(request, data["candidate"])
    evidence = Evidence(candidate)
    analysis = analyze_job(data["title"], data["description"])
    job = Job(
        organization=candidate.organization,
        title=data["title"],
        company=data["company"],
        location=data["location"],
        description=data["description"],
        url=data["url"],
        analysis=analysis,
        is_remote="remote" in f"{data['title']} {data['location']}".lower(),
        status="open",
    )
    result = matching.compute(candidate, job, evidence)
    how = classify(job)
    salary = analysis.get("salary") or {}
    return Response(
        {
            "eligibility": result["eligibility"]["status"],
            "eligibility_reasons": [c["reason"] for c in result["eligibility"]["checks"] if c["outcome"] != "pass"],
            "match": result["score"],
            "missing": result["missing_requirements"],
            "salary": salary.get("evidence", "not stated"),
            "remote_scope": how["scope"],
            "resume": _best_resume(candidate, analysis, evidence.years),
            "previous": _previous(candidate, data["url"], data["company"], data["title"]),
            "answers": [screening.answer(q, candidate, evidence) for q in data["questions"]],
        }
    )


@endpoint(["POST"])
def import_vacancy(request):
    data = _validated(request)
    candidate = _candidate(request, data["candidate"], write=True)
    raw = RawJob("", data["title"], data["company"], data["location"], data["description"], data["url"], data["url"])
    job, outcome = ingest.upsert(candidate.organization, raw, origin="extension")
    matching.match(candidate, job)
    return Response({"job": str(job.pk), "outcome": outcome})


def _package(application) -> dict:
    return {
        "id": str(application.pk),
        "state": application.state,
        "review_reasons": application.review_reasons,
        "documents": [{"kind": d.kind, "filename": d.filename} for d in application.documents.all()],
    }


@endpoint(["POST"])
def prepare(request):
    """Build the tailored resume and cover letter for an imported vacancy."""
    candidate = _candidate(request, request.data.get("candidate"), write=True)
    job = Job.objects.filter(organization=candidate.organization, pk=request.data.get("job")).first()
    if not job:
        raise NotFound("Vacancy not found")
    existing = candidate.applications.filter(job=job).first()
    if not existing:
        try:
            existing = engine.create_application(candidate, job, request.user)
            engine.prepare(existing, request.user)
        except engine.ApplicationError as exc:
            raise ValidationError(str(exc)) from exc
        existing.refresh_from_db()
    return Response(_package(existing))


def _application(request, pk, write=False) -> Application:
    application = Application.objects.filter(pk=pk, candidate__in=Candidate.objects.for_user(request.user, write=write)).first()
    if not application:
        raise NotFound("Application not found")
    return application


@endpoint(["GET"])
def fill(request, pk):
    """What may be typed into a form for this application: contact details, documents and approved answers."""
    application = _application(request, pk, write=True)
    candidate = application.candidate
    documents = [
        {"kind": d.kind, "filename": d.filename, "content": base64.b64encode(read_private(d.path)).decode()}
        for d in application.documents.all()
        if d.kind in ("resume", "cover_letter")
    ]
    audit.record("extension.form_data", actor=request.user, target=application)
    return Response(
        {
            "fields": engine._profile_fields(candidate),
            "cover_letter_text": application.cover_letter.text if application.cover_letter else "",
            "answers": [{"question": a["question"], "answer": a["answer"]} for a in application.answers if a.get("answer")],
            "documents": documents,
        }
    )


@endpoint(["POST"])
def answer(request, pk):
    application = _application(request, pk, write=True)
    questions = request.data.get("questions")
    if not isinstance(questions, list) or len(questions) > 40:
        raise ValidationError("questions must be a list")
    evidence = Evidence(application.candidate)
    return Response({"answers": [screening.answer(str(q)[:500], application.candidate, evidence) for q in questions]})


@endpoint(["POST"])
def submitted(request, pk):
    """The person pressed submit themselves; record it as their report."""
    application = _application(request, pk, write=True)
    try:
        engine.record_manual_submission(
            application,
            request.user,
            str(request.data.get("reference", "")),
            str(request.data.get("note", "Sent with the browser extension")),
        )
    except engine.ApplicationError as exc:
        raise ValidationError(str(exc)) from exc
    return Response(_package(application))


@endpoint(["GET"])
def applications(request):
    candidate = _candidate(request, request.query_params.get("candidate"))
    rows = candidate.applications.select_related("job").order_by("-updated_at")[:20]
    return Response({"applications": [{"id": str(a.pk), "title": a.job.title, "company": a.job.company, "state": a.state} for a in rows]})
