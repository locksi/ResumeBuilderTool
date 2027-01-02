import pytest
from django.urls import reverse

from apps.accounts import members
from apps.accounts.models import Membership
from apps.ai_engine import gateway
from apps.ai_engine.models import AIRequest
from apps.ai_engine.schemas import RewrittenBullets
from apps.applications import engine
from apps.core.models import AuditEvent
from apps.jobs import ingest
from apps.jobs.models import JobSource
from apps.jobs.raw import SourceError
from apps.notifications import tasks
from apps.notifications.models import NotificationOutbox


def test_an_owner_adds_changes_and_removes_a_member(user, org, other_user, client, candidates):
    client.force_login(user)
    url = reverse("members")
    client.post(url, {"action": "add", "organization": str(org.pk), "email": other_user.email, "role": "viewer"})
    membership = Membership.objects.get(user=other_user, organization=org)
    assert membership.role == "viewer" and other_user.email in client.get(url).content.decode()
    client.post(url, {"action": "role", "membership": str(membership.pk), "role": "owner"})
    membership.refresh_from_db()
    assert membership.role == "owner"
    client.post(url, {"action": "remove", "membership": str(membership.pk)})
    assert not Membership.objects.filter(pk=membership.pk).exists()


def test_limits_on_managing_members(user, org, other_user):
    mine = Membership.objects.get(user=user, organization=org)
    with pytest.raises(ValueError, match="at least one owner"):
        members.change(user, mine, None)
    members.add(user, org, other_user.email, "admin")
    with pytest.raises(PermissionError, match="owner role"):
        members.change(other_user, mine, "viewer")
    theirs = Membership.objects.get(user=other_user, organization=org)
    theirs.role = "viewer"
    theirs.save()
    with pytest.raises(PermissionError):
        members.change(other_user, theirs, "admin")


def test_an_outsider_cannot_touch_the_workspace(org, user, other_user, client):
    client.force_login(other_user)
    mine = Membership.objects.get(user=user, organization=org)
    assert client.post(reverse("members"), {"action": "remove", "membership": str(mine.pk)}).status_code == 404
    response = client.post(reverse("members"), {"action": "add", "organization": str(org.pk), "email": other_user.email, "role": "owner"})
    assert response.status_code == 404 and not Membership.objects.filter(user=other_user, organization=org).exists()


def test_failed_sign_ins_are_audited_and_a_password_change_is_announced(user, client):
    client.post(reverse("login"), {"email": user.email, "password": "not-it"})
    assert AuditEvent.objects.filter(action="auth.login_failed", actor=user).exists()
    user.set_password("a-long-test-password-1")
    user.save()
    client.force_login(user)
    new = "another-long-password-2"
    client.post(reverse("password_change"), {"old_password": "a-long-test-password-1", "new_password1": new, "new_password2": new})
    assert NotificationOutbox.objects.filter(user=user, kind="security").exists()


def test_a_source_that_keeps_failing_is_reported_once(user, org, monkeypatch):
    source = JobSource.objects.create(organization=org, kind="greenhouse", identifier="nowhere")

    def broken(*args):
        raise SourceError("HTTP 500")

    monkeypatch.setattr(ingest, "fetch", broken)
    for _ in range(5):
        with pytest.raises(SourceError):
            ingest.sync_source(source)
    assert NotificationOutbox.objects.filter(kind="source_failure").count() == 1


def test_the_weekly_summary_counts_the_weeks_movement(alex, job, user):
    engine.create_application(alex, job)
    application = engine.prepare(alex.applications.get())
    assert application.state == "REVIEW_REQUIRED"
    user.notify_weekly_summary = True
    user.save()
    tasks.weekly_summaries()
    tasks.weekly_summaries()
    (notice,) = NotificationOutbox.objects.filter(kind="weekly_summary")
    assert "Review Required: 1" in notice.body


def test_an_identical_request_is_answered_from_the_cache(alex):
    payload = {"bullets": ["Looked after servers."]}
    _, first = gateway.complete("rewrite_bullets", payload, RewrittenBullets, candidate=alex)
    _, second = gateway.complete("rewrite_bullets", payload, RewrittenBullets, candidate=alex)
    assert (first["cached"], second["cached"]) == (False, True) and AIRequest.objects.count() == 1
