"""Normalise, de-duplicate, version and store vacancies."""

import datetime as dt
import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from django.db import transaction
from django.utils import timezone

from apps.ats_engine.job_analysis import analyze_job, countries_in
from apps.ats_engine.similarity import embed
from apps.core import audit

from . import risk
from .models import Job, JobSource, JobVersion
from .sources import RawJob, SourceError, fetch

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
        if duplicate and not (source and duplicate.source_id == source.id and raw.external_id):
            duplicate.last_seen_at = timezone.now()
            duplicate.save(update_fields=["last_seen_at", "updated_at"])
            return duplicate, "duplicate"
    if existing and existing.content_hash == content_hash and existing.title == raw.title:
        existing.last_seen_at, existing.status = timezone.now(), "open"
        existing.save(update_fields=["last_seen_at", "status", "updated_at"])
        return existing, "unchanged"

    analysis = analyze_job(raw.title, raw.description)
    countries = countries_in(raw.location)
    risk_status, reasons = risk.assess(raw.title, raw.company, raw.description, raw.apply_url or url)
    values = {
        "title": raw.title[:250],
        "company": raw.company[:200],
        "location": raw.location[:250],
        "country": (raw.country.upper() or (countries[0] if len(countries) == 1 else ""))[:2],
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
        JobVersion.objects.create(job=job, number=job.version, description=job.description, analysis=analysis)
    return job, outcome


def sync_source(source: JobSource) -> dict:
    counts = dict.fromkeys(["created", "updated", "unchanged", "duplicate", "expired"], 0)
    try:
        raws = fetch(source.kind, source.identifier, source.company_name)
    except SourceError as exc:
        source.consecutive_failures += 1
        source.last_error = str(exc)[:300]
        source.last_sync_at = timezone.now()
        source.save()
        raise
    started = timezone.now()
    for raw in raws:
        _, outcome = upsert(source.organization, raw, source=source, origin=source.kind)
        counts[outcome] += 1
    # A board listing is complete, so vanished postings have closed. Search results are not complete.
    if source.kind != "remotive" and raws:
        counts["expired"] = source.jobs.filter(status="open", last_seen_at__lt=started).update(status="expired")
    source.consecutive_failures, source.last_error, source.last_sync_at, source.last_counts = 0, "", timezone.now(), counts
    source.save()
    audit.record("source.synced", target=source, counts=counts)
    return counts


def expire_stale(days: int = 45) -> int:
    cutoff = timezone.now() - dt.timedelta(days=days)
    stale = Job.objects.filter(status="open", last_seen_at__lt=cutoff)
    past = Job.objects.filter(status="open", analysis__deadline__regex=r"^\d{4}-\d{2}-\d{2}$").filter(
        analysis__deadline__lt=timezone.now().date().isoformat()
    )
    return stale.update(status="expired") + past.update(status="expired")
