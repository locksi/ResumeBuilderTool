import os

import pytest

from apps.accounts.services import current_organization, register_user
from apps.applications import tasks as application_tasks
from apps.candidates.models import CandidateConsent
from apps.core.demo import seed
from apps.jobs import ingest
from apps.jobs.sources import RawJob


@pytest.fixture(autouse=True)
def isolated_environment(settings, tmp_path, monkeypatch):
    settings.PRIVATE_STORAGE_ROOT = tmp_path / "private"
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.AI_PROVIDER = "mock"
    settings.AI_FALLBACK_PROVIDER = ""
    settings.AUTOMATION_ALLOWED_HOSTS = []
    if not settings.CHROMIUM_EXECUTABLE and os.path.exists("/opt/pw-browsers/chromium"):
        settings.CHROMIUM_EXECUTABLE = "/opt/pw-browsers/chromium"
    settings.STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    queued = []
    monkeypatch.setattr(application_tasks.submit_application, "delay", queued.append)
    from django.core.cache import cache

    cache.clear()
    return queued


@pytest.fixture
def queued(isolated_environment):
    return isolated_environment


@pytest.fixture
def user(db):
    return register_user("owner@example.com", "correct-horse-battery")


@pytest.fixture
def other_user(db):
    return register_user("intruder@example.com", "correct-horse-battery")


@pytest.fixture
def org(user):
    return current_organization(user)


@pytest.fixture
def candidates(org):
    return seed(org)


@pytest.fixture
def alex(candidates):
    return candidates[0]


def make_job(org, title="Infrastructure Engineer", company="Test Co", location="Remote - Worldwide", description=None, url=""):
    description = description or (
        "Work from anywhere in the world.\nResponsibilities\n- Administer Linux servers and automate provisioning with Ansible.\n"
        "- Deploy and monitor Docker services.\nRequirements\n- Linux\n- Ansible\n- Docker\n- Python"
    )
    job, _ = ingest.upsert(
        org,
        RawJob(external_id="", title=title, company=company, location=location, description=description, url=url, apply_url=url),
        origin="test",
    )
    return job


@pytest.fixture
def job(org):
    return make_job(org)


@pytest.fixture
def client_for(client):
    def login(user):
        client.force_login(user)
        return client

    return login


def consent(candidate, *kinds):
    for kind in kinds or CandidateConsent.Kind.values:
        CandidateConsent.objects.create(candidate=candidate, kind=kind)


def pytest_collection_modifyitems(config, items):
    if os.environ.get("CP_LIVE_TESTS") != "1":
        skip = pytest.mark.skip(reason="live tests need CP_LIVE_TESTS=1")
        for item in items:
            if "live" in item.keywords:
                item.add_marker(skip)
