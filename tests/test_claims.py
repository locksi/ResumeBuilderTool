"""Claims must match the profile: standing of credentials, depth of skills, years and authority."""

import datetime as dt

import pytest

from apps.ats_engine import integrity
from apps.candidates.models import Certification, Education, Employment, Skill
from apps.candidates.services import total_experience_years
from apps.resumes.builder import from_profile

pytestmark = pytest.mark.django_db


@pytest.fixture
def person(candidates):
    candidate = candidates[0]
    candidate.certifications.all().delete()
    candidate.education.all().delete()
    return candidate


def flagged(candidate, claim):
    return integrity.statement_problems(claim, integrity.Evidence(candidate))


def test_unfinished_and_lapsed_credentials_are_not_shown_as_held(person):
    Certification.objects.create(candidate=person, name="CompTIA Security+", expires=dt.date(2020, 5, 1))
    Certification.objects.create(candidate=person, name="Cisco Certified Network Associate", in_progress=True)
    Education.objects.create(candidate=person, degree="Bachelor of Science in Computing", in_progress=True)

    evidence = integrity.Evidence(person)
    assert "CompTIA Security+" not in evidence.terms and "Cisco Certified Network Associate" not in evidence.terms
    content = from_profile(person)
    ends = {item.title: item.end for s in content.sections for item in s.items}
    assert ends["CompTIA Security+"] == "Expired May 2020"
    assert ends["Cisco Certified Network Associate"] == "In progress"
    assert integrity.check(content, person) == []

    for section in content.sections:
        for item in section.items:
            if item.title in ("CompTIA Security+", "Bachelor of Science in Computing"):
                item.end = "2024"
    problems = integrity.check(content, person)
    assert any("expired" in p for p in problems) and any("still in progress" in p for p in problems)
    assert flagged(person, "Holds a bachelor degree in computing.")
    assert not flagged(person, "Studying for a bachelor degree in computing.")


def test_exposure_is_not_proficiency(person):
    Skill.objects.create(candidate=person, name="Kubernetes", level="exposure")
    content = from_profile(person)
    assert "Kubernetes (familiar)" in content.section("skills").keywords
    assert integrity.check(content, person) == []
    content.section("skills").keywords = ["Kubernetes"]
    assert "Overstated: Kubernetes is recorded as exposure only" in integrity.check(content, person)
    assert any("exposure only" in p for p in flagged(person, "Expert in Kubernetes."))


@pytest.mark.parametrize(
    "claim",
    [
        "Holds an active secret clearance.",
        "Managed a team of eight engineers.",
        "Twelve years of experience.",
        "Cut server costs by 40%.",
        "Directed national television advertising campaigns.",
    ],
)
def test_material_claims_without_a_source_are_flagged(person, claim):
    assert flagged(person, claim)


def test_overlapping_jobs_are_counted_once(person):
    person.employment.all().delete()
    for title in ("Technician", "Consultant"):
        Employment.objects.create(candidate=person, title=title, start_date=dt.date(2020, 1, 1), end_date=dt.date(2023, 1, 1))
    assert total_experience_years(person) == 3.0


def test_only_accepted_changes_are_applied_and_each_has_a_source(client, user, person):
    from apps.jobs import ingest
    from apps.jobs.raw import RawJob
    from apps.resumes import services

    person.organization.jobs.all().delete()
    job, _ = ingest.upsert(
        person.organization,
        RawJob(
            external_id="1",
            title="Linux Administrator",
            company="Acme",
            location="Kingston, Jamaica",
            url="https://jobs.example/1",
            description="Requirements\n- Linux\n- Bash\nDuties\n- Administer Linux servers and automate backups with Bash",
        ),
    )
    resume = services.create_resume(person, "Base")
    before = resume.draft
    client.force_login(user)
    response = client.post(f"/resumes/{resume.pk}/suggest/", {"job": job.pk})
    proposal = resume.proposals.get()
    assert response.headers["Location"] == f"/suggestions/{proposal.pk}/"
    assert proposal.changes and all(c["evidence"] for c in proposal.changes if c["kind"] != "headline")
    resume.refresh_from_db()
    assert resume.draft == before

    page = client.get(f"/suggestions/{proposal.pk}/").content.decode()
    assert "Source in your profile" in page and "Where each claim" in page
    keep = proposal.changes[0]
    client.post(f"/suggestions/{proposal.pk}/", {"accept": [keep["id"]]})
    resume.refresh_from_db()
    proposal.refresh_from_db()
    assert proposal.status == "applied" and proposal.accepted == [keep["id"]]
    assert resume.versions.first().note == "Approved changes"
    expected = services.change_list.apply(services.ResumeContent.model_validate(before), proposal.changes, {keep["id"]})
    assert resume.draft == expected.model_dump() != before


def test_every_claim_of_a_profile_resume_has_a_source(person):
    from apps.ats_engine import provenance

    rows = provenance.claims(from_profile(person), person)
    assert {"job_title", "employer", "employment_dates", "technical_skill"} <= {r["type"] for r in rows}
    assert [r for r in rows if not r["supported"]] == []
