import datetime as dt
import logging

from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

from . import ingest, matching
from .models import JobSource
from .sources import SourceError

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


@shared_task
def run_due_sources():
    now = timezone.now()
    due = [
        s
        for s in JobSource.objects.filter(enabled=True)
        if not s.last_sync_at or now - s.last_sync_at >= dt.timedelta(hours=s.interval_hours)
    ]
    for source in due:
        sync_source.delay(str(source.pk))
    return len(due)


@shared_task
def expire_jobs():
    return ingest.expire_stale()
