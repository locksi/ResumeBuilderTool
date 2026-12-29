from celery import shared_task
from django.utils import timezone

from apps.accounts.models import User

from . import service


@shared_task
def deliver_outbox():
    return service.deliver_pending()


@shared_task
def daily_summaries():
    from apps.analytics.metrics import dashboard
    from apps.candidates.models import Candidate

    today = timezone.now().date().isoformat()
    for user in User.objects.filter(notify_daily_summary=True, is_active=True):
        data = dashboard(Candidate.objects.for_user(user))
        body = "\n".join(f"{k.replace('_', ' ').title()}: {v}" for k, v in data["counts"].items())
        service.enqueue(user, "daily_summary", f"daily:{today}", f"CareerPilot daily summary — {today}", body)
