"""Every number here is computed from stored records."""

import csv
import datetime as dt
import io
import json
import math
from collections import Counter

from django.db.models import Avg, Sum
from django.utils import timezone
from openpyxl import Workbook

from apps.ai_engine.models import AIRequest
from apps.applications.models import Application
from apps.applications.states import SUBMITTED_STATES
from apps.jobs.models import Job, JobMatch

MIN_SAMPLE = 20
MATURITY_DAYS = 14
RESPONDED = {"UNDER_REVIEW", "INTERVIEW_REQUESTED", "INTERVIEW_SCHEDULED", "REJECTED", "OFFER_RECEIVED", "OFFER_ACCEPTED", "OFFER_DECLINED"}
INTERVIEWED = {"INTERVIEW_REQUESTED", "INTERVIEW_SCHEDULED", "OFFER_RECEIVED", "OFFER_ACCEPTED", "OFFER_DECLINED"}
OFFERED = {"OFFER_RECEIVED", "OFFER_ACCEPTED", "OFFER_DECLINED"}


def wilson(successes: int, total: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% confidence interval, as percentages."""
    if not total:
        return None
    p = successes / total
    centre = p + z * z / (2 * total)
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    scale = 1 + z * z / total
    return round(100 * max(0, centre - margin) / scale, 1), round(100 * min(1, (centre + margin) / scale), 1)


def rate(successes: int, total: int) -> dict:
    return {
        "count": successes,
        "of": total,
        "percent": round(100 * successes / total, 1) if total else None,
        "interval": wilson(successes, total),
        "insufficient_sample": total < MIN_SAMPLE,
    }


def _reached(application) -> set[str]:
    return {application.state} | {t.new for t in application.transitions.all()}


def conversion(applications) -> dict:
    """Recent applications with no reply yet are excluded: silence is not rejection."""
    cutoff = timezone.now() - dt.timedelta(days=MATURITY_DAYS)
    submitted = [(a, _reached(a)) for a in applications if a.submitted_at]
    mature = [(a, states) for a, states in submitted if a.submitted_at <= cutoff or states & RESPONDED]
    return {
        "submitted": len(submitted),
        "too_recent_to_judge": len(submitted) - len(mature),
        "response": rate(sum(bool(s & RESPONDED) for _, s in mature), len(mature)),
        "interview": rate(sum(bool(s & INTERVIEWED) for _, s in mature), len(mature)),
        "offer": rate(sum(bool(s & OFFERED) for _, s in mature), len(mature)),
    }


def filtered(candidates, start: dt.date | None = None, end: dt.date | None = None):
    queryset = (
        Application.objects.filter(candidate__in=candidates)
        .select_related("job", "candidate", "resume_version")
        .prefetch_related("transitions")
    )
    if start:
        queryset = queryset.filter(created_at__date__gte=start)
    if end:
        queryset = queryset.filter(created_at__date__lte=end)
    return queryset


GROUPS = {
    "source": lambda a: a.job.origin,
    "country": lambda a: a.job.country or "unknown",
    "company": lambda a: a.job.company or "unknown",
    "job_title": lambda a: a.job.title,
    "candidate": lambda a: a.candidate.full_name,
    "template": lambda a: a.resume_version.template if a.resume_version else "none",
    "match_band": lambda a: _band(a.match_score),
    "ats_band": lambda a: _band(a.ats_score),
    "month": lambda a: f"{a.created_at:%Y-%m}",
}


def _band(value) -> str:
    return "unscored" if value is None else "90-100" if value >= 90 else "80-89" if value >= 80 else "70-79" if value >= 70 else "below 70"


def breakdown(applications, group: str) -> list[dict]:
    buckets: dict[str, list] = {}
    for application in applications:
        buckets.setdefault(GROUPS[group](application), []).append(application)
    return sorted(({"label": k, "applications": len(v), **conversion(v)} for k, v in buckets.items()), key=lambda r: -r["applications"])


def dashboard(candidates, start=None, end=None) -> dict:
    applications = list(filtered(candidates, start, end))
    orgs = candidates.values("organization_id")
    states = Counter(a.state for a in applications)
    matches = JobMatch.objects.filter(candidate__in=candidates)
    ai = AIRequest.objects.filter(candidate__in=candidates).aggregate(
        cost=Sum("cost_usd"), tokens_in=Sum("input_tokens"), tokens_out=Sum("output_tokens")
    )
    attempts = [a for a in applications if a.state == "SUBMISSION_FAILED"]
    tried = [a for a in applications if a.state == "SUBMISSION_FAILED" or a.state == "SUBMISSION_UNCERTAIN" or a.submitted_at]
    spent = float(ai["cost"] or 0)
    return {
        "counts": {
            "jobs_discovered": Job.objects.filter(organization_id__in=orgs).count(),
            "eligible_jobs": matches.filter(eligibility="ELIGIBLE").count(),
            "high_match_jobs": matches.filter(score__gte=80).exclude(eligibility="INELIGIBLE").count(),
            "applications_prepared": sum(bool(a.resume_version_id) for a in applications),
            "applications_submitted": sum(a.state in SUBMITTED_STATES for a in applications),
            "requiring_review": states["REVIEW_REQUIRED"] + states["SUBMISSION_UNCERTAIN"],
            "awaiting_response": states["AWAITING_RESPONSE"],
            "interviews": states["INTERVIEW_REQUESTED"] + states["INTERVIEW_SCHEDULED"],
            "rejections": states["REJECTED"],
            "offers": sum(states[s] for s in OFFERED),
            "failed_submissions": len(attempts),
        },
        "average_ats": Application.objects.filter(pk__in=[a.pk for a in applications]).aggregate(v=Avg("ats_score"))["v"],
        "conversion": conversion(applications),
        "states": dict(states),
        "failure": rate(len(attempts), len(tried)),
        "ai_cost_per_application": round(spent / len(applications), 4) if applications else None,
        "by_month": sorted(Counter(f"{a.created_at:%Y-%m}" for a in applications).items()),
        "ai": {"cost_usd": float(ai["cost"] or 0), "tokens": (ai["tokens_in"] or 0) + (ai["tokens_out"] or 0)},
        "includes_demo_data": candidates.filter(is_demo=True).exists(),
    }


HEADERS = [
    "candidate",
    "job_title",
    "company",
    "country",
    "source",
    "state",
    "match_score",
    "ats_estimate",
    "eligibility",
    "submitted_at",
    "reference",
]


def _safe(value):
    """Spreadsheet programs execute cells that start with these characters."""
    return "'" + value if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def _rows(applications):
    for a in applications:
        yield [
            _safe(v)
            for v in (
                a.candidate.full_name,
                a.job.title,
                a.job.company,
                a.job.country,
                a.job.origin,
                a.state,
                a.match_score,
                a.ats_score,
                a.eligibility,
                a.submitted_at.isoformat() if a.submitted_at else "",
                a.confirmation_reference,
            )
        ]


def audit_csv(events) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["at", "who", "action", "target", "details"])
    for e in events:
        row = (e.created_at.isoformat(), e.actor.email if e.actor else "", e.action, f"{e.target_type} {e.target_id}".strip())
        writer.writerow([_safe(v) for v in (*row, json.dumps(e.details))])
    return buffer.getvalue().encode()


def export(applications, fmt: str) -> bytes:
    if fmt == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(HEADERS)
        writer.writerows(_rows(applications))
        return buffer.getvalue().encode()
    book = Workbook()
    sheet = book.active
    sheet.append(HEADERS)
    for row in _rows(applications):
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
