"""Several workers at once: one application is sent once, and limits hold."""

import datetime as dt
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import connection
from django.utils import timezone

from apps.applications import engine
from apps.applications.engine import GenericFormAdapter
from apps.applications.models import Application
from apps.applications.routes import Route
from apps.applications.states import transition
from tests.conftest import consent, make_job


def queued_application(candidate, title, age_days=0):
    job = make_job(candidate.organization, title=title, company=f"{title} Co", description="Requirements\n- Linux\n")
    application = engine.prepare(engine.create_application(candidate, job))
    application.approved_by = candidate.organization.memberships.first().user
    application.save()
    transition(application, "APPROVED", "test")
    transition(application, "QUEUED", "test")
    Application.objects.filter(pk=application.pk).update(created_at=timezone.now() - dt.timedelta(days=age_days))
    return application


def run_together(monkeypatch, ids):
    """Submit from one thread per id, with a stand-in browser that records each time it would click."""
    clicks = []

    class Outcome:
        status, reason, reference, confirmation_text, screenshot, log, unanswered = "confirmed", "", "R1", "ok", b"", [], []

    def run(self, plan):
        blocks = self.before_submit()
        if blocks:
            outcome = Outcome()
            outcome.status, outcome.reason = "review_required", "; ".join(blocks)
            return outcome
        clicks.append(plan.url)
        return Outcome()

    monkeypatch.setattr(engine, "route_for", lambda job: Route("automated_form", "test", job.url, ""))
    monkeypatch.setattr(GenericFormAdapter, "run", run)
    start = Barrier(len(ids))

    def worker(pk):
        try:
            start.wait(timeout=20)
            return engine.submit(pk)
        finally:
            connection.close()

    with ThreadPoolExecutor(len(ids)) as pool:
        return list(pool.map(worker, ids)), clicks


def test_one_application_is_sent_once_however_many_workers_pick_it_up(transactional_db, monkeypatch, alex):
    consent(alex, "auto_submit")
    application = queued_application(alex, "Alpha")
    results, clicks = run_together(monkeypatch, [application.pk] * 8)
    assert len(clicks) == 1 and results.count("confirmed") == 1
    assert sum(r.startswith("skipped") for r in results) == 7


def test_daily_limit_holds_across_workers_for_applications_prepared_earlier(transactional_db, monkeypatch, alex):
    consent(alex, "auto_submit")
    from apps.applications.policy import policy_for

    policy = policy_for(alex)
    policy.max_per_day = 20
    policy.save()
    ids = [queued_application(alex, title, age_days=3).pk for title in ("Beta", "Gamma", "Delta")]
    policy.max_per_day = 1
    policy.save()
    _, clicks = run_together(monkeypatch, ids)
    assert len(clicks) <= 1
