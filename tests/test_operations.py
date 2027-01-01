"""Recovery, storage, retention, export and monitoring."""

import datetime as dt
import io
import zipfile

import boto3
from django.utils import timezone
from moto import mock_aws

from apps.applications import engine, tasks
from apps.applications.models import Application
from apps.core import retention
from apps.core import tasks as core_tasks
from apps.core.storage import delete_private, local_copies, private_storage, read_private, save_private
from apps.documents.services import import_document
from apps.resumes.models import ResumeExport
from tests.conftest import make_job


def prepared(candidate, title="Operations Engineer"):
    job = make_job(candidate.organization, title=title, description="Requirements\n- Linux\n")
    return engine.prepare(engine.create_application(candidate, job))


def test_broker_outage_leaves_the_application_queued_and_it_is_sent_later(
    alex, user, queued, monkeypatch, django_capture_on_commit_callbacks
):
    application = prepared(alex)

    def down(_):
        raise ConnectionError("redis is down")

    monkeypatch.setattr(tasks.submit_application, "delay", down)
    with django_capture_on_commit_callbacks(execute=True):
        engine.approve(application, user)
    assert Application.objects.get(pk=application.pk).state == "QUEUED"

    sent = []
    monkeypatch.setattr(tasks.submit_application, "delay", sent.append)
    assert engine.requeue_waiting() == 0  # too recent: the first message may still be in flight
    assert engine.requeue_waiting(minutes=-1) == 1 and sent == [str(application.pk)]


def test_private_files_can_live_in_an_s3_bucket(db, settings, monkeypatch):
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "test")
    settings.S3_BUCKET, settings.S3_REGION, settings.S3_ENCRYPT = "cp-private", "us-east-1", True
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="cp-private")
        path, digest = save_private("documents/x", "txt", b"hello")
        assert read_private(path) == b"hello" and len(digest) == 64
        with local_copies([(path, "Alex_Resume.txt")]) as copies:
            assert open(copies[0], "rb").read() == b"hello" and copies[0].endswith("/Alex_Resume.txt")
        head = boto3.client("s3", region_name="us-east-1").head_object(Bucket="cp-private", Key=path)
        assert head["ServerSideEncryption"] == "AES256"
        delete_private(path)
        assert not private_storage().exists(path)
    assert not list(settings.PRIVATE_STORAGE_ROOT.rglob("*.txt"))


def test_export_with_files_and_retention(alex, user, client):
    import_document(alex, "cv.txt", b"Alex Morgan\nalex@example.com\nSkills\nLinux\n", user)
    application = prepared(alex)
    client.force_login(user)
    response = client.get(f"/candidates/{alex.pk}/export/?files=1")
    names = zipfile.ZipFile(io.BytesIO(response.getvalue())).namelist()
    assert "candidate-export.json" in names
    assert any(n.startswith("documents/") and n.endswith("cv.txt") for n in names)
    assert any(n.startswith(f"applications/{application.pk}/") for n in names)

    assert retention.purge_old_files() == {"exports": 0, "evidence": 0}  # off by default
    exports = list(ResumeExport.objects.all())
    assert exports
    ResumeExport.objects.update(created_at=timezone.now() - dt.timedelta(days=40))
    assert retention.purge_old_files(30)["exports"] == len(exports)
    assert not private_storage().exists(exports[0].path)
    assert Application.objects.filter(pk=application.pk).exists()


def test_metrics_report_workers_and_queues(client, db, settings):
    settings.METRICS_TOKEN = "t" * 20
    core_tasks.heartbeat("submission")
    body = client.get("/metrics", headers={"Authorization": "Bearer " + "t" * 20}).content.decode()
    assert 'careerpilot_worker_heartbeat_age_seconds{queue="submission"}' in body
    assert 'careerpilot_queue_depth{queue="celery"}' in body


def test_https_redirect_leaves_health_checks_alone(client, db, settings):
    settings.SECURE_SSL_REDIRECT, settings.SECURE_HSTS_SECONDS = True, 3600
    assert client.get("/health/").status_code == 200
    assert client.get("/accounts/login/").status_code == 301
    assert client.get("/accounts/login/", secure=True)["Strict-Transport-Security"] == "max-age=3600"
