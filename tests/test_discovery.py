"""Feed parsing, pay, dates, expiry and de-duplication. Fixtures mirror the shape of the real feeds."""

import datetime as dt
import json

import httpx
import pytest
from django.utils import timezone

from apps.ats_engine import vacancy_facts
from apps.ats_engine.job_analysis import analyze_job
from apps.jobs import currency, feeds, ingest, sources, tasks
from apps.jobs.models import Job

WWR = b"""<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><item>
<title>Acme: Support Engineer</title><region>Anywhere in the World</region><description>&lt;p&gt;Linux&lt;/p&gt;</description>
<pubDate>Wed, 30 Dec 2026 19:11:10 +0000</pubDate><expires_at>Fri, 29 Jan 2099 19:11:10 +0000</expires_at>
<link>https://weworkremotely.com/remote-jobs/acme-support?utm=x</link></item></channel></rss>"""
REMOTEOK = [
    {"legal": "terms"},
    {
        "id": "7",
        "position": "SRE",
        "company": "Acme",
        "location": "US Only",
        "tags": ["devops"],
        "url": "https://remoteOK.com/remote-jobs/7",
        "description": "<p>Linux</p><p>Please mention the word PEAR and tag abc</p>",
        "salary_min": "90000",
        "salary_max": "120000",
        "date": "2026-12-31T15:00:04+00:00",
    },
]
JOBBANK = b"""<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom"><entry>
<title>network administrator</title><link href="https://www.jobbank.gc.ca/jobsearch/jobposting/51"/>
<updated>2026-12-30T10:48:00Z</updated>
<summary type="html">&lt;strong&gt;Location:&lt;/strong&gt; Bolton (ON)&lt;br /&gt;&lt;strong&gt;Employer:&lt;/strong&gt; Precast</summary>
</entry></feed>"""
OSC = """<a href="https://osc.gov.jm/wp-content/uploads/2026/12/Analyst.pdf">Policy Analyst &#8211; Ministry of X</a>
<a href="/about">About &#8211; us</a>"""


def test_feed_parsers():
    wwr = feeds.parse_weworkremotely(WWR)[0]
    assert (wwr.company, wwr.title, wwr.location) == ("Acme", "Support Engineer", "Remote - Anywhere in the World")
    assert wwr.expires_at.year == 2099 and wwr.url.endswith("acme-support")
    ok = feeds.parse_remoteok(REMOTEOK, "devops")[0]
    assert ok.salary["max"] == 120000 and "PEAR" not in ok.description
    assert feeds.parse_remoteok(REMOTEOK, "marketing") == []
    bank = feeds.parse_jobbank_feed(JOBBANK)[0]
    assert (bank.external_id, bank.company, bank.location, bank.country) == ("51", "Precast", "Bolton (ON), Canada", "CA")
    osc = feeds.parse_osc_listing(OSC)
    assert [(j.title, j.company, j.country) for j in osc] == [("Policy Analyst", "Ministry of X", "JM")]
    rss = feeds.parse_feed(WWR, "Dept")[0]
    assert rss.company == "Dept" and rss.description == "Linux"
    with pytest.raises(sources.SourceError):
        feeds.parse_feed(b'<!DOCTYPE x [<!ENTITY a "b">]><rss/>', "")


@pytest.mark.parametrize(
    "text,expected",
    [
        ("salary: J$4,479,584 per annum.", (4479584, 4479584, "JMD", "year")),
        ("Salary $ 2,220 to $ 2,590 BIWEEKLY bi-weekly", (2220, 2590, "", "biweekly")),
        ("Pay: C$25.50 per hour", (25.5, 25.5, "CAD", "hour")),
        ("$80k - $100k", (80000, 100000, "", "year")),
        ("We raised $50,000,000 in funding", None),
        ("Save $20 on lunch", None),
    ],
)
def test_salary_is_only_read_when_it_is_pay(text, expected):
    found = vacancy_facts.salary(text)
    assert (None if found is None else (found["min"], found["max"], found["currency"], found["period"])) == expected


def test_deadlines_and_work_permit_wording():
    assert vacancy_facts.deadline("submitted no later than Thursday,\n31st December, 2026, to:") == "2026-12-31"
    assert vacancy_facts.deadline("Advertised until 2027-01-21") == "2027-01-21"
    assert vacancy_facts.deadline("Closing date: March 3, 2027") == "2027-03-03"
    assert vacancy_facts.deadline("Apply by 31 February 2027") == ""
    job = analyze_job("Tech", "Do not apply if you are not authorized to work in Canada.")
    assert job["sponsorship"] == "no" and job["work_authorization_countries"] == ["CA"]


def raw(**kwargs):
    base = {
        "external_id": "",
        "title": "SRE",
        "company": "Acme Ltd",
        "location": "Remote",
        "description": "Linux",
        "url": "https://a.example/1",
    }
    return sources.RawJob(**{**base, "is_remote": True, **kwargs})


@pytest.mark.django_db
def test_same_remote_role_on_two_boards_is_one_vacancy(org):
    first, _ = ingest.upsert(org, raw())
    other = raw(location="Remote - Anywhere in the World", description="Different words", url="https://b.example/9")
    second, outcome = ingest.upsert(org, other, origin="remoteok")
    assert outcome == "duplicate" and second == first and second.also_seen == [{"origin": "remoteok", "url": "https://b.example/9"}]
    limited = raw(location="Remote - US Only", description="US", url="https://c.example/2")
    assert ingest.upsert(org, limited)[1] == "created"


@pytest.mark.django_db
def test_pay_is_annualised_and_past_vacancies_are_closed(org):
    job, _ = ingest.upsert(org, raw(location="Kingston, Jamaica", is_remote=False, description="Salary $200,000 per month"))
    assert (job.salary_max, job.salary_currency) == (2_400_000, "JMD")
    old = raw(title="Clerk", url="https://a.example/2", description="Apply by 1 March 2020")
    assert ingest.upsert(org, old)[0].status == "expired"
    gone = raw(title="Cook", url="https://a.example/3", expires_at=timezone.now() - dt.timedelta(days=1))
    assert ingest.upsert(org, gone)[0].status == "expired"


@pytest.mark.django_db
def test_detail_pages_are_read_once_and_vanished_circulars_close(org, monkeypatch):
    source = org.job_sources.create(kind="jamaica_osc", identifier="all")
    read = []
    monkeypatch.setattr(feeds, "robots", lambda url: (True, 0))

    def get(url, **kwargs):
        read.append(url)
        return httpx.Response(200, content=OSC.encode())

    monkeypatch.setattr(feeds, "_get", get)
    monkeypatch.setattr("apps.documents.files.extract_text", lambda kind, content: ("Duties of the post. " * 20, []))
    assert ingest.sync_source(source)["created"] == 1
    assert ingest.sync_source(source)["unchanged"] == 1 and sum(u.endswith(".pdf") for u in read) == 1
    OSC_GONE = '<a href="https://osc.gov.jm/wp-content/uploads/2027/01/New.pdf">Nurse – Ministry of Health</a>'
    monkeypatch.setattr(feeds, "_get", lambda url, **kw: httpx.Response(200, content=OSC_GONE.encode()))
    assert ingest.sync_source(source) == {"created": 1, "updated": 0, "unchanged": 0, "duplicate": 0, "expired": 1}


@pytest.mark.django_db
def test_recheck_closes_only_on_a_definite_answer(org, monkeypatch):
    for n, title in enumerate(["Gone", "Filled", "Broken", "Open"]):
        ingest.upsert(org, raw(title=title, url=f"https://a.example/{n}", description=title))
    Job.objects.update(last_seen_at=timezone.now() - dt.timedelta(days=10))

    def get(url, **kwargs):
        if url.endswith("/2"):
            raise httpx.ConnectError("down")
        status, body = {"0": (404, ""), "1": (200, "This position has been filled"), "3": (200, "Apply now")}[url[-1]]
        return httpx.Response(status, text=body)

    monkeypatch.setattr(ingest, "safe_get", get)
    assert ingest.recheck_pages() == 2
    assert set(Job.objects.filter(status="open").values_list("title", flat=True)) == {"Broken", "Open"}


@pytest.mark.django_db
def test_currency_conversion_needs_a_current_table(monkeypatch):
    assert currency.convert(100, "USD", "JMD") is None
    today = int(timezone.now().timestamp())
    table = {"result": "success", "time_last_update_unix": today, "rates": {"USD": 1, "JMD": 160, "CAD": 1.4}}
    monkeypatch.setattr(currency, "safe_get", lambda *a, **k: httpx.Response(200, json=table))
    currency.refresh()
    assert currency.convert(100, "USD", "JMD") == 16000 and currency.convert(16000, "JMD", "CAD") == 140
    assert currency.convert(1, "USD", "XYZ") is None


@pytest.mark.django_db
def test_candidate_interval_shortens_source_interval_but_not_below_the_polite_minimum(org):
    source = org.job_sources.create(kind="remotive", identifier="x", interval_hours=24)
    assert tasks.due_interval(source, {org.pk: 1}) == dt.timedelta(hours=6)
    assert tasks.due_interval(source, {}) == dt.timedelta(hours=24)


def test_job_bank_labels_do_not_run_into_values():
    page = (
        "<main><h1>Technician</h1><dl><dt>Salary</dt><dd><span>$2,220 to $2,590</span><span>BIWEEKLY</span></dd></dl>"
        + "<p>Maintain networks and servers for the office.</p>" * 10
        + "<p>Advertised until</p><p>2027-01-21</p><h2>Show how to apply</h2><p>secret</p></main>"
    )
    job = feeds.jobbank_detail(page, raw(description=""))
    assert "secret" not in job.description and "Advertised until 2027-01-21" in job.description
    assert vacancy_facts.salary(job.description)["min"] == 2220


@pytest.mark.parametrize(("code", "iso"), [("JM", "JM"), ("CA", "CA"), ("US", "US"), ("GB", "GB")])
def test_country_codes_in_structured_data_are_understood(code, iso):
    from apps.ats_engine.job_analysis import countries_in
    from apps.jobs.raw import job_posting

    data = {"@type": "JobPosting", "title": "Clerk", "jobLocation": {"address": {"addressLocality": "Town", "addressCountry": code}}}
    posting = job_posting(f'<script type="application/ld+json">{json.dumps(data)}</script>', "https://example.org/j")
    assert countries_in(posting.location) == [iso]


def test_smartrecruiters_and_recruitee_postings_are_read(monkeypatch):
    posting = {
        "id": "71",
        "name": "Network Technician",
        "company": {"name": "Island Net", "identifier": "islandnet"},
        "location": {"city": "Kingston", "country": "jm", "remote": False, "fullLocation": "Kingston, Jamaica"},
        "releasedDate": "2026-12-20T07:00:00.000Z",
        "postingUrl": "https://jobs.smartrecruiters.com/islandnet/71",
        "applyUrl": "https://jobs.smartrecruiters.com/islandnet/71?oga=true",
        "jobAd": {
            "sections": {
                "companyDescription": {"title": "About us", "text": "<p>Long history.</p>"},
                "jobDescription": {"title": "Job Description", "text": "<p>Maintain switches.</p>"},
                "qualifications": {"title": "Qualifications", "text": "<ul><li>CCNA</li></ul>"},
            }
        },
    }
    job = feeds.smartrecruiters_job(posting, "")
    assert (job.title, job.company, job.country, job.is_remote) == ("Network Technician", "Island Net", "JM", False)
    assert "CCNA" in job.description and "Long history" not in job.description and job.posted_at.year == 2026

    offers = {
        "offers": [
            {
                "id": 5,
                "title": "Support Agent",
                "status": "published",
                "company_name": "Shoal",
                "location": "Anywhere",
                "country_code": "CA",
                "remote": True,
                "description": "<p>Answer tickets.</p>",
                "requirements": "<p>Linux</p>",
                "salary": {"min": "60000", "max": "70000", "currency": "CAD", "period": "year"},
                "careers_url": "https://shoal.example/o/support",
                "published_at": "2026-12-31 08:41:59 UTC",
                "close_at": None,
            },
            {"id": 6, "title": "Hidden", "status": "draft"},
        ]
    }
    (job,) = feeds.parse_recruitee(offers, "")
    assert job.location == "Remote - Anywhere" and "Linux" in job.description and "CAD 60000 - 70000 per year" in job.description
    assert job.posted_at.year == 2026 and job.expires_at is None


def test_a_recruitee_identifier_cannot_point_somewhere_else():
    for identifier in ("evil.example/x", "a.b", "127.0.0.1", "x#"):
        with pytest.raises(sources.SourceError):
            sources.fetch("recruitee", identifier)
