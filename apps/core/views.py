import hmac
import time

import redis
from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Gauge, generate_latest


def health(request):
    return JsonResponse({"status": "ok"})


def ready(request):
    checks = {}
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        checks["database"] = True
    except Exception:
        checks["database"] = False
    try:
        cache.set("ready", 1, 5)
        checks["cache"] = cache.get("ready") == 1
    except Exception:
        checks["cache"] = False
    ok = all(checks.values())
    return JsonResponse({"status": "ok" if ok else "degraded", "checks": checks}, status=200 if ok else 503)


def _queue_depths() -> dict[str, int]:
    try:
        client = redis.Redis.from_url(settings.REDIS_URL, socket_timeout=2, socket_connect_timeout=2)
        return {name: int(client.llen(name)) for name in ("celery", "submission")}  # type: ignore[arg-type]
    except redis.RedisError:
        return {}


def metrics(request):
    """Prometheus metrics, computed from the database. Requires METRICS_TOKEN; disabled when unset."""
    token = request.headers.get("Authorization", "").removeprefix("Bearer ")
    if not settings.METRICS_TOKEN or not hmac.compare_digest(token.encode(), settings.METRICS_TOKEN.encode()):
        return HttpResponseForbidden("forbidden")
    from django.db.models import Count, Sum

    from apps.ai_engine.models import AIRequest
    from apps.applications.models import Application, ApplicationAttempt
    from apps.jobs.models import JobSource
    from apps.notifications.models import MailAccount, NotificationOutbox

    from .models import SystemSetting

    registry = CollectorRegistry()
    apps_gauge = Gauge("careerpilot_applications", "Applications by state", ["state"], registry=registry)
    for row in Application.objects.values("state").annotate(n=Count("id")):
        apps_gauge.labels(row["state"]).set(row["n"])
    outbox = Gauge("careerpilot_outbox", "Notifications by status", ["status"], registry=registry)
    for row in NotificationOutbox.objects.values("status").annotate(n=Count("id")):
        outbox.labels(row["status"]).set(row["n"])
    Gauge("careerpilot_source_failures", "Consecutive failures across sources", registry=registry).set(
        JobSource.objects.aggregate(n=Sum("consecutive_failures"))["n"] or 0
    )
    Gauge("careerpilot_ai_cost_usd_total", "Recorded AI cost", registry=registry).set(
        float(AIRequest.objects.aggregate(n=Sum("cost_usd"))["n"] or 0)
    )
    attempts = Gauge("careerpilot_submission_attempts", "Submission attempts by outcome", ["outcome"], registry=registry)
    for row in ApplicationAttempt.objects.values("outcome").annotate(n=Count("id")):
        attempts.labels(row["outcome"] or "unfinished").set(row["n"])
    Gauge("careerpilot_mailboxes_failing", "Connected mailboxes whose last check failed", registry=registry).set(
        MailAccount.objects.exclude(last_error="").count()
    )
    beat = Gauge("careerpilot_worker_heartbeat_age_seconds", "Seconds since a worker served each queue", ["queue"], registry=registry)
    for row in SystemSetting.objects.filter(key__startswith="heartbeat:"):
        beat.labels(row.key.split(":", 1)[1]).set(max(0, time.time() - float(row.value)))
    if depth := _queue_depths():
        waiting = Gauge("careerpilot_queue_depth", "Tasks waiting in the broker", ["queue"], registry=registry)
        for name, size in depth.items():
            waiting.labels(name).set(size)
    return HttpResponse(generate_latest(registry), content_type=CONTENT_TYPE_LATEST)
