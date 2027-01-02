import datetime as dt

import pytest
from django.utils import timezone

from apps.ats_engine import vacancy_facts
from apps.jobs import currency, ingest, search
from apps.jobs.arrangement import classify
from apps.jobs.models import SavedSearch
from apps.jobs.raw import RawJob

pytestmark = pytest.mark.django_db


@pytest.fixture
def person(candidates):
    candidate = candidates[0]
    candidate.country = "JM"
    candidate.save()
    candidate.organization.jobs.all().delete()
    return candidate


def add(candidate, number, title="Linux Support Engineer", location="Remote - Worldwide", body="", **extra):
    raw = RawJob(
        str(number), title, f"Company {number}", location, body or "Support Linux servers.", f"https://jobs.example/{number}", **extra
    )
    return ingest.upsert(candidate.organization, raw)[0]


def test_work_arrangements_are_quoted_not_guessed(person):
    job = add(
        person,
        1,
        body="Hired as an independent contractor through an employer of record. You need 4 hours of overlap with Eastern time. "
        "The salary range applies to candidates in the United States.",
    )
    how = classify(job)
    assert how["scope"] == "worldwide" and how["contractor"] and how["employer_of_record"] and how["timezone"]
    assert how["pay_countries"] == ["US"] and how["sponsorship"] == "unknown" and how["relocation_required"] == ""
    assert classify(add(person, 2, location="Remote", body="Join us."))["scope"] == "unstated"
    assert classify(add(person, 3, location="Remote - US", body="Join us!"))["limited_to"] == ["US"]


def test_day_rates_and_the_pay_basis_are_read():
    found = vacancy_facts.salary("Base salary USD 300 - 400 per day")
    assert (found["period"], found["basis"], vacancy_facts.annual(found["max"], "day")) == ("day", "base", 104000)
    assert vacancy_facts.salary("OTE: $90,000 - $110,000 per year")["basis"] == "total"


def test_each_vacancy_lands_in_one_category(person):
    paid = {"min": 70000, "max": 90000, "currency": "USD", "period": "year"}
    low = {"min": 20000, "max": 30000, "currency": "USD", "period": "year"}
    add(person, 1, salary=paid)
    add(person, 2, salary=low)
    add(person, 3)
    add(person, 4, location="Remote", salary=paid)
    add(person, 5, location="Remote - US", salary=paid)
    add(person, 6, salary=paid, body="Support Linux. The salary range applies to candidates in the United States.")
    add(person, 7, salary=paid, expires_at=timezone.now() - dt.timedelta(days=2))
    add(person, 8, salary=paid, expires_at=timezone.now() - dt.timedelta(days=30))
    profile = SavedSearch.objects.create(candidate=person, name="t", titles=["Linux Support Engineer"], min_salary=60000)
    found = {key: sorted(r["job"].external_id or r["job"].company[-1] for r in rows) for key, rows in search.run(profile).items()}
    assert found == {
        "verified": ["1"],
        "potential": ["2"],
        "salary_unverified": ["3", "6"],
        "unclear": ["4"],
        "ineligible": ["5"],
        "expired": ["7"],
    }
    profile.preset = "worldwide_remote"
    rows = search.run(profile)
    assert not rows["ineligible"] and not rows["unclear"]


def test_conversion_needs_a_rate(person):
    assert currency.convert(100, "JMD", "USD", None) is None


def test_saved_search_screens(client, user, other_user, person):
    client.force_login(user)
    add(person, 1)
    response = client.post(
        "/searches/",
        {
            "candidate": person.pk,
            "name": "Remote",
            "preset": "remote_jamaica",
            "titles": "Linux Support Engineer",
            "salary_currency": "usd",
        },
    )
    assert response.status_code == 302
    assert "Verified matches (1)" in client.get(response.headers["Location"]).content.decode()
    client.force_login(other_user)
    assert client.get(response.headers["Location"]).status_code == 404
