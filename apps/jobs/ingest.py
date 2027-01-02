"""Normalise, de-duplicate, version and store vacancies."""

import datetime as dt
import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from django.db import transaction
from django.utils import timezone

from apps.ats_engine import vacancy_facts
from apps.ats_engine.job_analysis import analyze_job, countries_in
from apps.ats_engine.similarity import embed
from apps.core import audit
from apps.core.net import safe_get
from apps.notifications import service

from . import risk
from .eligibility import location_scope
from .models import Job, JobSource, JobVersion
from .sources import COMPLETE, RawJob, SourceError, fetch

CURRENCY_OF = {"JM": "JMD", "CA": "CAD", "US": "USD", "GB": "GBP", "TT": "TTD", "BB": "BBD", "AU": "AUD", "NZ": "NZD"}
CLOSED_WORDING = re.compile(r"no longer accepting applications|position has been filled|this job (has expired|is closed)", re.I)

TRACKING = re.compile(r"^(utm_|gh_src|lever-|source$|ref$|fbclid|gclid)")


def canonical_url(url: str) -> str:
    if not url:
        return ""
    p = urlparse(url.strip())
    query = urlencode([(k, v) for k, v in parse_qsl(p.query) if not TRACKING.match(k)])
    return urlunparse((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), "", query, ""))


def _key(*parts: str) -> str:
    cleaned = "|".join(re.sub(r"\W+", " ", re.sub(r"\b(ltd|limited|inc|llc|corp|company)\b\.?", "", p.lower())).strip() for p in parts)
    return hashlib.sha256(cleaned.encode()).hexdigest()


def annual_salary(raw: RawJob, analysis: dict, country: str) -> dict:
    none: dict = {"salary_min": None, "salary_max": None, "salary_currency": ""}
    stated = raw.salary or analysis.get("salary")
    if not stated:
        return none
    # A bare "$" takes the currency of the vacancy's country; with neither, the figure is not comparable.
    code = stated.get("currency") or CURRENCY_OF.get(country, "")
    if not code:
        return none
    low, high = (vacancy_facts.annual(stated[k], stated["period"]) for k in ("min", "max"))
    return {"salary_min": low, "salary_max": high, "salary_currency": code[:3]}


def closed(job: Job) -> bool:
    now = timezone.now()
    deadline = job.analysis.get("deadline", "")
    return bool(job.expires_at and job.expires_at < now) or bool(deadline and deadline < now.date().isoformat())


def _same_remote_role(jobs, raw: RawJob):
    """Boards word a remote location differently; same employer, title and permitted region is one vacancy."""
    if not (raw.company and (raw.is_remote or "remote" in raw.location.lower())):
        return None
    scope = sorted(location_scope(raw.location))
    for job in jobs.filter(is_remote=True, title__iexact=raw.title):
        if _key(job.company) == _key(raw.company) and sorted(location_scope(job.location)) == scope:
            return job
    return None


def upsert(organization, raw: RawJob, source: JobSource | None = None, origin: str = "manual") -> tuple[Job, str]:
    """Return (job, 'created' | 'updated' | 'unchanged' | 'duplicate')."""
    url = canonical_url(raw.url)
    content_hash = hashlib.sha256(raw.description.encode()).hexdigest()
    fingerprint = _key(raw.company, raw.title, raw.location)
    jobs = Job.objects.filter(organization=organization)
    existing = None
    if source and raw.external_id:
        existing = jobs.filter(source=source, external_id=raw.external_id).first()
    if existing is None and url:
        existing = jobs.filter(url=url).first()
    if existing is None:
        # Cross-source duplicate: same employer, title and place, or an identical description.
        duplicate = jobs.filter(fingerprint=fingerprint).first() if raw.company else None
        if duplicate is None:
            same_text = jobs.filter(content_hash=content_hash, title__iexact=raw.title)
            duplicate = next((j for j in same_text if not raw.company or not j.company or _key(j.company) == _key(raw.company)), None)
        duplicate = duplicate or _same_remote_role(jobs, raw)
        if duplicate and not (source and duplicate.source_id == source.id and raw.external_id):
            duplicate.last_seen_at = timezone.now()
            seen = {"origin": origin, "url": url}
            if url and url != duplicate.url and seen not in duplicate.also_seen:
                duplicate.also_seen = [*duplicate.also_seen, seen][-10:]
            duplicate.save(update_fields=["last_seen_at", "also_seen", "updated_at"])
            return duplicate, "duplicate"
    if existing and existing.content_hash == content_hash and existing.title == raw.title:
        existing.expires_at = raw.expires_at or existing.expires_at
        existing.last_seen_at = timezone.now()
        existing.status = "expired" if closed(existing) else "open"
        existing.save(update_fields=["last_seen_at", "status", "expires_at", "updated_at"])
        return existing, "unchanged"

    analysis = analyze_job(raw.title, raw.description)
    countries = countries_in(raw.location)
    risk_status, reasons = risk.assess(raw.title, raw.company, raw.description, raw.apply_url or url)
    country = (raw.country.upper() or (countries[0] if len(countries) == 1 else ""))[:2]
    values = {
        "title": raw.title[:250],
        "company": raw.company[:200],
        "location": raw.location[:250],
        "country": country,
        "expires_at": raw.expires_at,
        **annual_salary(raw, analysis, country),
        "is_remote": raw.is_remote or bool(re.search(r"\bremote\b", f"{raw.title} {raw.location}", re.I)),
        "url": url[:600],
        "apply_url": (raw.apply_url or url)[:600],
        "description": raw.description,
        "analysis": analysis,
        "content_hash": content_hash,
        "fingerprint": fingerprint,
        "posted_at": raw.posted_at,
        "last_seen_at": timezone.now(),
        "status": "open",
        "risk_status": risk_status,
        "risk_reasons": reasons,
        "embedding": embed(f"{raw.title}\n{raw.description}"),
    }
    with transaction.atomic():
        if existing:
            for field, value in values.items():
                setattr(existing, field, value)
            existing.version += 1
            existing.save()
            job, outcome = existing, "updated"
        else:
            job = Job.objects.create(organization=organization, source=source, origin=origin, external_id=raw.external_id, **values)
            outcome = "created"
        if closed(job):
            job.status = "expired"
            job.save(update_fields=["status"])
        JobVersion.objects.create(job=job, number=job.version, description=job.description, analysis=analysis)
    return job, outcome


def sync_source(source: JobSource) -> dict:
    counts = dict.fromkeys(["created", "updated", "unchanged", "duplicate", "expired"], 0)
    try:
        known = set(source.jobs.values_list("external_id", flat=True))
        raws = fetch(source.kind, source.identifier, source.company_name, known)
    except SourceError as exc:
        source.consecutive_failures += 1
        source.last_error = str(exc)[:300]
        source.last_sync_at = timezone.now()
        source.save()
        if source.consecutive_failures == 3:
            service.source_failing(source)
        raise
    started = timezone.now()
    for raw in raws:
        if not raw.description:  # still listed; its page was read on an earlier sync
            if job := source.jobs.filter(external_id=raw.external_id).first():
                job.last_seen_at = timezone.now()
                job.status = "expired" if closed(job) else "open"
                job.save(update_fields=["last_seen_at", "status", "updated_at"])
                counts["unchanged"] += 1
            continue
        _, outcome = upsert(source.organization, raw, source=source, origin=source.kind)
        counts[outcome] += 1
    if source.kind in COMPLETE and raws:
        counts["expired"] = source.jobs.filter(status="open", last_seen_at__lt=started).update(status="expired")
    source.consecutive_failures, source.last_error, source.last_sync_at, source.last_counts = 0, "", timezone.now(), counts
    source.save()
    audit.record("source.synced", target=source, counts=counts)
    return counts


def expire_stale(days: int = 45) -> int:
    now = timezone.now()
    stale = Job.objects.filter(status="open", last_seen_at__lt=now - dt.timedelta(days=days))
    dated = Job.objects.filter(status="open", expires_at__lt=now)
    past = Job.objects.filter(status="open", analysis__deadline__regex=r"^\d{4}-\d{2}-\d{2}$").filter(
        analysis__deadline__lt=now.date().isoformat()
    )
    return sum(query.update(status="expired") for query in (stale, dated, past))


def recheck_pages(limit: int = 20) -> int:
    """Ask the page itself about vacancies that their source can no longer vouch for (feeds, imports).

    Only a definite answer closes a vacancy: 404, 410 or wording that says so. Errors leave it open.
    """
    cutoff = timezone.now() - dt.timedelta(days=3)
    due = (
        Job.objects.filter(status="open", last_seen_at__lt=cutoff)
        .exclude(url="")
        .exclude(source__kind__in=COMPLETE)
        .order_by("last_seen_at")[:limit]
    )
    expired = 0
    for job in due:
        try:
            response = safe_get(job.url, max_bytes=3 * 1024 * 1024)
        except Exception:  # noqa: BLE001, S112 - unreachable is not closed
            continue
        if response.status_code in (404, 410) or (response.status_code == 200 and CLOSED_WORDING.search(response.text)):
            job.status = "expired"
            job.save(update_fields=["status", "updated_at"])
            expired += 1
    return expired
