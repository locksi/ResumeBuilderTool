from celery import shared_task
from django.utils import timezone

from . import retention
from .models import SystemSetting


@shared_task
def heartbeat(queue: str):
    """Runs on the named queue, so /metrics can show how long since a worker served it."""
    SystemSetting.objects.update_or_create(key=f"heartbeat:{queue}", defaults={"value": timezone.now().timestamp()})


@shared_task
def purge_old_files():
    return retention.purge_old_files()
