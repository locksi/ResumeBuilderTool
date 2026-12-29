import pytest

from apps.accounts.models import Membership
from apps.accounts.services import current_organization, register_user
from apps.applications import engine
from apps.candidates.models import Candidate, CandidateAccess
from apps.documents.services import import_document
from apps.resumes.services import create_resume

pytestmark = pytest.mark.django_db


@pytest.fixture
def private_things(alex, org, job, user):
    document = import_document(alex, "cv.txt", b"Alex Morgan\nSkills\nLinux, Docker", user)
    resume = create_resume(alex, "CV")
    application = engine.prepare(engine.create_application(alex, job))
    return {
        "candidate": alex,
        "document": document,
        "resume": resume,
        "version": resume.versions.first(),
        "application": application,
        "app_doc": application.documents.first(),
        "letter": application.cover_letter,
        "job": job,
    }


def urls(t):
    c = t["candidate"].pk
    return [
        f"/candidates/{c}/",
        f"/candidates/{c}/edit/profile/",
        f"/candidates/{c}/export/",
        f"/candidates/{c}/delete/",
        f"/candidates/{c}/documents/{t['document'].pk}/",
        f"/candidates/{c}/documents/{t['document'].pk}/download/",
        f"/candidates/{c}/screening/",
        f"/resumes/{t['resume'].pk}/",
        f"/resumes/{t['resume'].pk}/preview/",
        f"/versions/{t['version'].pk}/export/pdf/",
        f"/versions/{t['version'].pk}/compare/",
        f"/applications/{t['application'].pk}/",
        f"/applications/documents/{t['app_doc'].pk}/",
        f"/letters/{t['letter'].pk}/",
        f"/letters/{t['letter'].pk}/export/pdf/",
        f"/jobs/{t['job'].pk}/",
        f"/api/v1/candidates/{c}/",
        f"/api/v1/resumes/{t['resume'].pk}/",
        f"/api/v1/applications/{t['application'].pk}/",
        f"/api/v1/jobs/{t['job'].pk}/",
        f"/api/v1/resumes/{t['resume'].pk}/export/pdf/",
    ]


def test_owner_can_reach_every_page(client_for, user, private_things):
    client = client_for(user)
    for url in urls(private_things):
        assert client.get(url).status_code == 200, url


def test_other_tenant_gets_nothing(client_for, other_user, private_things):
    client = client_for(other_user)
    for url in urls(private_things):
        assert client.get(url).status_code == 404, url
    for listing in ("/candidates/", "/applications/", "/jobs/", "/letters/", "/resumes/", "/notifications/", "/analytics/"):
        assert b"Alex Morgan" not in client.get(listing).content


def test_other_tenant_cannot_write_or_submit(client_for, other_user, private_things):
    client = client_for(other_user)
    a = private_things["application"]
    state = a.state
    assert client.post(f"/applications/{a.pk}/do/", {"action": "approve"}).status_code == 404
    assert client.post(f"/api/v1/applications/{a.pk}/approve/").status_code == 404
    response = client.post("/api/v1/applications/", {"candidate": str(a.candidate_id), "job": str(a.job_id)})
    assert response.status_code == 403
    a.refresh_from_db()
    assert a.state == state


def test_own_candidate_cannot_be_applied_to_foreign_job(client_for, other_user, private_things):
    mine = Candidate.objects.create(organization=current_organization(other_user), full_name="Other Person")
    client = client_for(other_user)
    assert client.post("/api/v1/applications/", {"candidate": str(mine.pk), "job": str(private_things["job"].pk)}).status_code == 400
    with pytest.raises(engine.ApplicationError):
        engine.create_application(mine, private_things["job"])


def test_viewer_reads_but_cannot_change(client_for, org, alex):
    viewer = register_user("viewer@example.com", "correct-horse-battery")
    viewer.memberships.all().delete()
    Membership.objects.create(user=viewer, organization=org, role="viewer")
    client = client_for(viewer)
    assert client.get(f"/candidates/{alex.pk}/").status_code == 200
    assert client.post(f"/candidates/{alex.pk}/consent/auto_submit/", {"grant": "1"}).status_code == 403
    assert client.patch(f"/api/v1/candidates/{alex.pk}/", {"full_name": "X"}, content_type="application/json").status_code == 404


def test_limited_member_sees_only_granted_candidate(org, candidates):
    limited = register_user("limited@example.com", "correct-horse-battery")
    limited.memberships.all().delete()
    Membership.objects.create(user=limited, organization=org, role="limited")
    assert not Candidate.objects.for_user(limited).exists()
    CandidateAccess.objects.create(candidate=candidates[1], user=limited, can_edit=False)
    assert list(Candidate.objects.for_user(limited)) == [candidates[1]]
    assert not Candidate.objects.for_user(limited, write=True).exists()
