"""Saved searches: which vacancies a candidate's criteria select, and how sure we are about each."""

import datetime as dt

from django.utils import timezone

from apps.ats_engine.integrity import Evidence
from apps.ats_engine.job_analysis import REGIONS
from apps.ats_engine.similarity import tokens

from . import currency, eligibility
from .arrangement import classify

CATEGORIES = [
    ("verified", "Verified matches"),
    ("potential", "Potential matches"),
    ("salary_unverified", "Salary unverified"),
    ("unclear", "Eligibility unclear"),
    ("ineligible", "Ineligible"),
    ("expired", "Expired within seven days"),
]
CARICOM = REGIONS["CARIBBEAN"]


PRESETS = {
    "any": ("Any vacancy", lambda job, how: True),
    "worldwide_remote": ("Worldwide remote", lambda job, how: how["scope"] == "worldwide"),
    "remote_jamaica": (
        "Remote, open to Jamaican residents",
        lambda job, how: how["scope"] in ("worldwide", "unstated") or (job.is_remote and eligibility.in_scope("JM", how["limited_to"])),
    ),
    "canada_international": (
        "Canadian, accepting applicants from abroad",
        lambda job, how: job.country == "CA" and bool(how["accepts_international"] or how["sponsorship"] == "yes"),
    ),
    "canada_relocation": ("Canadian, relocation", lambda job, how: job.country == "CA" and not job.is_remote),
    "visa_sponsored": ("Visa sponsorship offered", lambda job, how: how["sponsorship"] == "yes"),
    "jamaica_government": ("Jamaican government", lambda job, how: job.origin == "jamaica_osc"),
    "caricom": ("CARICOM", lambda job, how: job.country in CARICOM or any(c == "CARIBBEAN" or c in CARICOM for c in how["limited_to"])),
    "part_time_remote": ("Part-time remote", lambda job, how: job.is_remote and "part_time" in job.analysis.get("employment_types", [])),
    "contract": ("Contract", lambda job, how: "contract" in job.analysis.get("employment_types", []) or bool(how["contractor"])),
}


def title_matches(job_title: str, wanted: list[str]) -> bool:
    words = set(tokens(job_title))
    return not wanted or any(set(tokens(title)) <= words for title in wanted if tokens(title))


def _recently_expired(job, today: dt.date) -> bool:
    if job.expires_at:
        ended = job.expires_at.date()
    elif deadline := job.analysis.get("deadline"):
        ended = dt.date.fromisoformat(deadline)
    else:
        ended = job.updated_at.date()
    return today - dt.timedelta(days=7) <= ended <= today


def _salary(profile, candidate, job, how, rates) -> tuple[str, str]:
    """('meets' | 'below' | 'unverified' | 'not_required', reason)."""
    if not profile.min_salary:
        return "not_required", ""
    if not job.salary_max:
        return "unverified", "No pay is stated"
    if how["pay_countries"] and not eligibility.in_scope(candidate.country.upper(), how["pay_countries"]):
        return "unverified", f"The stated pay is for other locations: {how['pay_limited_to']}"
    top = currency.convert(job.salary_max, job.salary_currency, profile.salary_currency, rates)
    if top is None:
        return "unverified", f"No current exchange rate from {job.salary_currency} to {profile.salary_currency}"
    rate_note = ""
    if job.salary_currency != profile.salary_currency and rates:
        rate_note = f" (converted at rates of {rates['as_of']})"
    outcome = "meets" if top >= profile.min_salary else "below"
    word = "meets" if outcome == "meets" else "is below"
    return outcome, f"Up to {profile.salary_currency} {top:,} a year {word} {profile.min_salary:,}{rate_note}"


def categorise(profile, job, evidence: Evidence, rates=None, today: dt.date | None = None) -> dict | None:
    """One category and the reasons for it; None when the job is outside the search."""
    today = today or timezone.localdate()
    candidate = profile.candidate
    how = classify(job)
    if not PRESETS[profile.preset][1](job, how) or job.excluded:
        return None
    if job.status != "open":
        if not _recently_expired(job, today):
            return None
        return {"category": "expired", "reasons": ["The vacancy has closed and cannot be applied to"], "arrangement": how}
    checks = eligibility.assess(candidate, job, evidence, today)
    titled = title_matches(job.title, profile.titles)
    pay, pay_reason = _salary(profile, candidate, job, how, rates)
    problems = [c["reason"] for c in checks["checks"] if c["outcome"] != "pass"]
    notes = [pay_reason] if pay_reason else []
    if checks["status"] == eligibility.INELIGIBLE:
        # A list of everything one cannot apply to is noise, so only roles that were searched for are explained.
        return {"category": "ineligible", "reasons": problems, "arrangement": how} if titled else None
    if checks["status"] in (eligibility.UNCLEAR, eligibility.MANUAL):
        category, reasons = "unclear", problems + notes
    elif pay == "unverified" and titled:
        category, reasons = "salary_unverified", notes + problems
    elif not titled or pay == "below" or checks["status"] == eligibility.LIKELY:
        category = "potential"
        reasons = ([] if titled else ["The title is not one you listed"]) + notes + problems
    else:
        category, reasons = "verified", ["Title, eligibility and pay criteria are met", *notes]
    return {"category": category, "reasons": reasons, "arrangement": how}


def run(profile, limit: int = 1000) -> dict[str, list]:
    evidence, rates, today = Evidence(profile.candidate), currency.table(), timezone.localdate()
    out: dict[str, list] = {key: [] for key, _ in CATEGORIES}
    jobs = profile.candidate.organization.jobs.order_by("status", "-created_at")[:limit]
    for job in jobs:
        if found := categorise(profile, job, evidence, rates, today):
            out[found["category"]].append({"job": job, **found})
    return out


DEMO = {
    "name": "International Linux, infrastructure and Python",
    "preset": "remote_jamaica",
    "titles": [
        "Linux System Administrator",
        "Linux Support Engineer",
        "Infrastructure Engineer",
        "Technical Integration Engineer",
        "Application Support Engineer",
        "Systems Engineer",
        "Cloud Support Engineer",
        "Junior DevOps Engineer",
        "Python Developer",
        "Django Developer",
        "Network Operations Engineer",
    ],
    "min_salary": 60000,
    "salary_currency": "USD",
}
