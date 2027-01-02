import pytest

from apps.core.net import UnsafeURL, check_public_url
from apps.jobs import eligibility, ingest, matching, risk, sources
from apps.jobs.models import Job
from tests.conftest import make_job

GREENHOUSE = {
    "jobs": [
        {
            "id": 1,
            "title": "Engineer",
            "location": {"name": "Remote, Canada"},
            "content": "&lt;p&gt;Requirements&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Linux&lt;/li&gt;&lt;/ul&gt;&lt;script&gt;x()&lt;/script&gt;",
            "absolute_url": "https://boards.greenhouse.io/x/jobs/1?gh_src=abc",
            "updated_at": "2026-01-01T00:00:00Z",
        }
    ]
}
LEVER = [
    {
        "id": "a",
        "text": "Analyst",
        "categories": {"location": "Kingston"},
        "descriptionPlain": "About the role",
        "lists": [{"text": "Requirements", "content": "<li>SQL</li>"}],
        "hostedUrl": "https://jobs.lever.co/x/a",
        "applyUrl": "https://jobs.lever.co/x/a/apply",
        "createdAt": 1700000000000,
    }
]
ASHBY = {
    "jobs": [
        {
            "id": "b",
            "title": "Dev",
            "location": "Remote",
            "isRemote": True,
            "descriptionPlain": "Python",
            "jobUrl": "https://jobs.ashbyhq.com/x/b",
            "publishedAt": "2026-02-01T00:00:00+00:00",
        },
        {"id": "c", "title": "Hidden", "isListed": False},
    ]
}
REMOTIVE = {
    "jobs": [
        {
            "id": 9,
            "title": "Support",
            "company_name": "R Co",
            "candidate_required_location": "Worldwide",
            "description": "<p>Help Desk</p>",
            "url": "https://remotive.com/9",
            "salary": "$40,000 - $50,000",
            "publication_date": "2026-02-01T00:00:00",
        }
    ]
}


def test_adapter_parsers():
    g = sources.parse_greenhouse(GREENHOUSE, "X")[0]
    assert "• Linux" in g.description and "x()" not in g.description and g.is_remote
    lever = sources.parse_lever(LEVER, "L")[0]
    assert "• SQL" in lever.description and lever.apply_url.endswith("apply")
    assert [j.title for j in sources.parse_ashby(ASHBY, "A")] == ["Dev"]
    assert sources.parse_remotive(REMOTIVE, "")[0].location == "Remote - Worldwide"


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/x",
        "http://localhost/",
        "http://169.254.169.254/meta",
        "http://10.0.0.5/",
        "file:///etc/passwd",
        "http://user:pw@example.com/",
        "http://example.com:8080/",
    ],
)
def test_ssrf_blocked(url):
    with pytest.raises(UnsafeURL):
        check_public_url(url)


@pytest.mark.django_db
def test_sync_deduplicates_versions_and_expires(org, monkeypatch):
    source = org.job_sources.create(kind="greenhouse", identifier="x", company_name="X")
    feed = {"jobs": sources.parse_greenhouse(GREENHOUSE, "X")}
    monkeypatch.setattr(ingest, "fetch", lambda *a: feed["jobs"])
    assert ingest.sync_source(source)["created"] == 1
    assert ingest.sync_source(source)["unchanged"] == 1
    feed["jobs"][0].description += "\nPython"
    assert ingest.sync_source(source)["updated"] == 1
    job = source.jobs.get()
    assert job.version == 2 and job.versions.count() == 2 and "gh_src" not in job.url
    copy = sources.RawJob(
        external_id="",
        title="Engineer",
        company="X Ltd",
        location="Remote, Canada",
        description="Different wording",
        url="https://elsewhere.example/1",
    )
    assert ingest.upsert(org, copy)[1] == "duplicate"
    feed["jobs"] = [
        sources.RawJob(
            external_id="2", title="Other", company="X", location="", description="Linux role", url="https://boards.greenhouse.io/x/jobs/2"
        )
    ]
    assert ingest.sync_source(source)["expired"] == 1
    assert Job.objects.get(pk=job.pk).status == "expired"


@pytest.mark.django_db
def test_source_failure_is_recorded(org, monkeypatch):
    source = org.job_sources.create(kind="lever", identifier="x")

    def boom(*a):
        raise sources.SourceError("down")

    monkeypatch.setattr(ingest, "fetch", boom)
    with pytest.raises(sources.SourceError):
        ingest.sync_source(source)
    source.refresh_from_db()
    assert source.consecutive_failures == 1 and source.last_error == "down"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "location,description,expected",
    [
        ("Remote - Worldwide", "Requirements\n- Linux", "ELIGIBLE"),
        ("Remote", "Requirements\n- Linux", "ELIGIBILITY_UNCLEAR"),
        ("Remote - US", "Requirements\n- Linux", "INELIGIBLE"),
        ("Remote", "Open to applicants. Must be based in CARICOM for this remote role.", "ELIGIBLE"),
        ("Toronto, Canada", "Requirements\n- Linux", "ELIGIBILITY_UNCLEAR"),
        ("Toronto, Canada", "Visa sponsorship is available.", "LIKELY_ELIGIBLE"),
        ("Toronto, Canada", "We cannot sponsor work permits.", "INELIGIBLE"),
        ("Kingston, Jamaica", "Requirements\n- Linux", "ELIGIBLE"),
        ("Kingston, Jamaica", "Requirements\n- CCNP is required", "INELIGIBLE"),
        ("Kingston, Jamaica", "Requirements\n- Master's degree required", "INELIGIBLE"),
        ("Kingston, Jamaica", "Requirements\n- French fluency required", "INELIGIBLE"),
        ("Kingston, Jamaica", "An active security clearance is required.", "INELIGIBLE"),
        ("Kingston, Jamaica", "Only Jamaican citizens may apply. Must be a citizen.", "REQUIRES_MANUAL_REVIEW"),
    ],
)
def test_eligibility(alex, org, location, description, expected):
    job = make_job(org, location=location, description=description)
    result = eligibility.assess(alex, job)
    assert result["status"] == expected, result["checks"]


@pytest.mark.django_db
def test_match_scores_and_explains(alex, org, candidates):
    good = matching.match(alex, make_job(org))
    bad = matching.match(
        alex,
        make_job(
            org,
            title="Staff Nurse",
            company="Y",
            location="Kingston, Jamaica",
            description="Requirements\n- Registered Nurse licence required\n- Patient Care",
        ),
    )
    assert good.score > 85 and good.eligibility == "ELIGIBLE" and good.action in ("priority", "auto_candidate")
    assert bad.eligibility == "INELIGIBLE" and bad.action == "skip" and bad.details["missing_requirements"]
    assert good.details["explanation"] and good.details["supporting_evidence"]["Linux"]


def test_scam_indicators():
    status, reasons = risk.assess(
        "Data Entry", "", "A registration fee is required. Contact us at jobs@gmail.com on WhatsApp.", "http://bit.ly/x"
    )
    assert status == "HIGH_RISK" and "Asks for an upfront fee" in reasons
    assert risk.assess("Engineer", "Acme", "Linux role", "https://acme.example/jobs")[0] == "LOW_RISK"


@pytest.mark.live
@pytest.mark.parametrize(
    "kind,identifier",
    [
        ("greenhouse", "gitlab"),
        ("lever", "leverdemo"),
        ("ashby", "ashby"),
        ("remotive", "python"),
        ("smartrecruiters", "smartrecruiters"),
        ("recruitee", "bunq"),
    ],
)
def test_live_public_job_apis(kind, identifier):
    jobs = sources.fetch(kind, identifier)
    assert jobs and jobs[0].title and jobs[0].url.startswith("https://") and len(jobs[0].description) > 20
