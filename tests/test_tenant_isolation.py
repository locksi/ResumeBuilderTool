"""Every web route that takes an identifier, requested with another workspace's records.

A new route with an identifier fails this test until it is listed here, so it cannot be added without being checked.
"""

from django.urls import URLPattern

from apps.accounts.services import current_organization
from apps.applications.models import Application, ApplicationDocument, Appointment, CoverLetter, SubmissionEvidence
from apps.documents.models import Document
from apps.jobs.models import JobSource, SavedSearch
from apps.resumes.models import ChangeProposal, Resume, ResumeVersion
from config.urls import urlpatterns
from tests.conftest import make_job

MARK = "zz-private-marker"


def records(org):
    from apps.candidates.models import Candidate

    candidate = Candidate.objects.create(organization=org, full_name=f"{MARK} Person", email="p@example.test")
    job = make_job(org, title=f"{MARK} role", company=f"{MARK} company")
    resume = Resume.objects.create(candidate=candidate, name=f"{MARK} resume", draft={})
    version = ResumeVersion.objects.create(resume=resume, number=1, content={}, template="ats_standard", profile_version=1)
    document = Document.objects.create(
        candidate=candidate, original_name=f"{MARK}.pdf", path="documents/none", sha256="0" * 64, size=1, mime="application/pdf"
    )
    application = Application.objects.create(candidate=candidate, job=job, state="REVIEW_REQUIRED")
    return {
        "candidate": candidate,
        "job": job,
        "resume": resume,
        "version": version,
        "document": document,
        "application": application,
        "appointment": Appointment.objects.create(application=application, kind="contact"),
        "attachment": ApplicationDocument.objects.create(application=application, kind="resume", filename=MARK, path="x", sha256="0" * 64),
        "evidence": SubmissionEvidence.objects.create(application=application, kind="note", text=MARK),
        "letter": CoverLetter.objects.create(candidate=candidate, job=job, text=MARK),
        "proposal": ChangeProposal.objects.create(resume=resume, job=job, base={}, changes=[]),
        "search": SavedSearch.objects.create(candidate=candidate, name=MARK),
        "source": JobSource.objects.create(organization=org, kind="rss", identifier=f"https://example.test/{MARK}", company_name=MARK),
    }


def routes():
    for pattern in urlpatterns:
        if isinstance(pattern, URLPattern) and "<uuid:" in str(pattern.pattern):
            yield str(pattern.pattern)


def fill(route: str, theirs: dict) -> str:
    prefixes = {
        "candidates/": "candidate",
        "resumes/": "resume",
        "versions/": "version",
        "suggestions/": "proposal",
        "searches/": "search",
        "jobs/sources/": "source",
        "jobs/": "job",
        "letters/": "letter",
        "applications/documents/": "attachment",
        "applications/": "application",
        "settings/email/": "source",  # any identifier that is not one of the caller's mailboxes
    }
    first = next(name for prefix, name in prefixes.items() if route.startswith(prefix))
    url = route.replace("<uuid:pk>", str(theirs[first].pk), 1)
    for parameter, value in (
        ("<uuid:document>", theirs["document"].pk),
        ("<uuid:job>", theirs["job"].pk),
        ("<uuid:item>", theirs["document"].pk),
        ("<uuid:evidence>", theirs["evidence"].pk),
        ("<str:part>", "profile"),
        ("<str:kind>", "auto_submit"),
        ("<str:section>", "skills"),
        ("<str:action>", "save"),
        ("<str:fmt>", "pdf"),
    ):
        url = url.replace(parameter, str(value))
    assert "<" not in url, route
    return "/" + url


def snapshot(theirs: dict) -> dict:
    return {name: type(r).objects.filter(pk=r.pk).values().first() for name, r in theirs.items()}


def test_no_route_reads_or_changes_another_workspaces_records(user, other_user, client_for):
    theirs = records(current_organization(other_user))
    before = snapshot(theirs)
    client = client_for(user)
    checked = 0
    for route in routes():
        url = fill(route, theirs)
        for method, data in (("get", {}), ("post", {"action": "delete", "confirm": theirs["candidate"].full_name, "grant": "1"})):
            response = getattr(client, method)(url, data)
            assert response.status_code in (302, 403, 404, 405), f"{method.upper()} {url}: {response.status_code}"
            if response.status_code == 302:
                assert str(theirs["candidate"].pk) not in response.url or method == "post", url
            assert MARK.encode() not in response.content, url
            checked += 1
    assert checked > 60
    assert snapshot(theirs) == before
    assert not theirs["candidate"].consents.exists() and not Application.objects.filter(candidate__organization__memberships__user=user)
