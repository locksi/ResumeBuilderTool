"""A real Celery worker consuming from a real Redis broker."""

import pytest
import redis
from celery.contrib.testing.worker import start_worker

from apps.notifications import service
from apps.notifications.models import NotificationOutbox
from apps.notifications.tasks import deliver_outbox
from config.celery import app

BROKER = "redis://localhost:6379/14"


@pytest.fixture
def live_broker(settings):
    try:
        redis.Redis.from_url(BROKER).ping()
    except redis.RedisError:
        pytest.skip("Redis is not running")
    saved = {k: app.conf[k] for k in ("broker_url", "result_backend", "task_always_eager")}
    app.conf.update(broker_url=BROKER, result_backend=BROKER, task_always_eager=False)
    redis.Redis.from_url(BROKER).flushdb()
    yield
    app.conf.update(saved)


@pytest.mark.django_db(transaction=True)
def test_worker_delivers_the_outbox(live_broker, user):
    service.enqueue(user, "test", "celery", "Through the worker", "body")
    with start_worker(app, perform_ping_check=False, pool="solo", loglevel="WARNING"):
        result = deliver_outbox.delay().get(timeout=30)
    assert result["sent"] == 1
    assert NotificationOutbox.objects.get().status == "sent"
