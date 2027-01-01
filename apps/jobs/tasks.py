import datetime as dt
import logging

from celery import shared_task
from django.core.cache import cache
from django.db.models import Min
from django.utils import timezone

from apps.candidates.models import CandidatePreference

from . import currency, ingest, matching
from .models import JobSource
from .sources import MIN_INTERVAL, SourceError

log = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3)
def sync_source(self, source_id: str):
    lock = f"lock:source:{source_id}"
    if not cache.add(lock, 1, 600):
        return "already running"
    try:
        source = JobSource.objects.get(pk=source_id, enabled=True)
        counts = ingest.sync_source(source)
        for candidate in source.organization.candidates.all():
            matching.match_all(candidate)
        return counts
    except SourceError as exc:
        raise self.retry(exc=exc, countdown=60 * 2**self.request.retries)
    finally:
        cache.delete(lock)


def due_interval(source: JobSource, preferred: dict) -> dt.timedelta:
    """The source's interval, shortened if a candidate asked to look more often, never below the polite minimum."""
    hours = min(source.interval_hours, preferred.get(source.organization_id) or source.interval_hours)
    return dt.timedelta(hours=max(hours, MIN_INTERVAL.get(source.kind, 1)))


@shared_task
def run_due_sources():
    now = timezone.now()
    preferred = dict(CandidatePreference.objects.values_list("candidate__organization_id").annotate(hours=Min("discovery_interval_hours")))
    due = [s for s in JobSource.objects.filter(enabled=True) if not s.last_sync_at or now - s.last_sync_at >= due_interval(s, preferred)]
    for source in due:
        sync_source.delay(str(source.pk))
    return len(due)


@shared_task
def expire_jobs():
    return ingest.expire_stale() + ingest.recheck_pages()


@shared_task
def refresh_exchange_rates():
    return currency.refresh()["as_of"]
