import datetime as dt

from celery import shared_task
from django.db.models import Count
from django.utils import timezone

from apps.accounts.models import User
from apps.applications.models import ApplicationStateTransition
from apps.candidates.models import Candidate

from . import mailbox, service
from .inbox import ConsentMissing
from .models import MailAccount


@shared_task
def deliver_outbox():
    return service.deliver_pending()


@shared_task
def daily_summaries():
    from apps.analytics.metrics import dashboard

    today = timezone.now().date().isoformat()
    for user in User.objects.filter(notify_daily_summary=True, is_active=True):
        data = dashboard(Candidate.objects.for_user(user))
        body = "\n".join(f"{k.replace('_', ' ').title()}: {v}" for k, v in data["counts"].items())
        service.enqueue(user, "daily_summary", f"daily:{today}", f"CareerPilot daily summary — {today}", body)


@shared_task
def weekly_summaries():
    """What moved in the last seven days, for people who ask for it."""
    now = timezone.now()
    year, number, _ = now.isocalendar()
    week = f"{year}-{number:02d}"
    for user in User.objects.filter(notify_weekly_summary=True, is_active=True):
        moved = (
            ApplicationStateTransition.objects.filter(
                application__candidate__in=Candidate.objects.for_user(user), created_at__gte=now - dt.timedelta(days=7)
            )
            .values("new")
            .annotate(n=Count("application", distinct=True))
            .order_by("new")
        )
        lines = [f"{row['new'].replace('_', ' ').title()}: {row['n']}" for row in moved]
        body = "Applications that reached each stage in the last seven days:\n" + ("\n".join(lines) or "None")
        service.enqueue(user, "weekly_summary", f"weekly:{week}", f"CareerPilot weekly summary — week {week}", body)


@shared_task
def check_mailboxes():
    checked = 0
    for account in MailAccount.objects.select_related("candidate"):
        try:
            mailbox.sync(account)
            checked += 1
        except (ConsentMissing, mailbox.MailError):
            continue  # recorded on the account and shown in settings
    return checked


@shared_task
def follow_ups():
    return service.follow_up_reminders()


@shared_task
def upcoming_reminders():
    return service.appointment_reminders() + service.deadline_reminders()
