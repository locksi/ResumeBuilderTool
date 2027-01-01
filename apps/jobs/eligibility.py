"""Employment eligibility from explicit requirements only. Separate from suitability scoring.

Protected characteristics are never inputs.
"""

import datetime as dt
import re

from apps.ats_engine.integrity import Evidence
from apps.ats_engine.job_analysis import REGIONS, countries_in
from apps.ats_engine.optimizer import highest_degree
from apps.candidates.models import CandidatePreference

ELIGIBLE = "ELIGIBLE"
LIKELY = "LIKELY_ELIGIBLE"
UNCLEAR = "ELIGIBILITY_UNCLEAR"
INELIGIBLE = "INELIGIBLE"
MANUAL = "REQUIRES_MANUAL_REVIEW"


def in_scope(country: str, scope: list[str]) -> bool:
    return any(country == entry or country in REGIONS.get(entry, ()) for entry in scope)


def location_scope(location: str) -> list[str]:
    """'Remote - US' or 'Remote, EU' restricts a remote job just as the description can."""
    scope = countries_in(location)
    lowered = location.lower()
    scope += [r for r in REGIONS if r.lower() in lowered]
    if re.search(r"\bemea\b|\beurope\b", lowered):
        scope.append("EU")
    if "latin america" in lowered and "LATAM" not in scope:
        scope.append("LATAM")
    if re.search(r"\bamericas\b", lowered) and "AMERICAS" not in scope:
        scope.append("AMERICAS")
    return scope


def assess(candidate, job, evidence: Evidence | None = None, today: dt.date | None = None) -> dict:
    evidence = evidence or Evidence(candidate)
    preference = getattr(candidate, "preference", None) or CandidatePreference(candidate=candidate)
    analysis = job.analysis
    today = today or dt.date.today()
    checks: list[dict] = []

    def add(name, outcome, reason, proof=""):
        checks.append({"check": name, "outcome": outcome, "reason": reason, "evidence": proof})

    home = candidate.country.upper()
    authorized = {c.upper() for c in preference.authorized_countries}
    if not home:
        add("residence", "unclear", "Candidate country of residence is not set")

    if job.status != "open":
        add("vacancy", "fail", "The vacancy is no longer open")
    deadline = analysis.get("deadline", "")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", deadline) and deadline < today.isoformat():
        add("deadline", "fail", "The application deadline has passed", deadline)

    sponsorship = analysis.get("sponsorship", "unknown")
    if job.is_remote:
        scope = analysis.get("remote_scope") or location_scope(job.location)
        proof = analysis.get("remote_scope_evidence") or job.location
        if scope:
            if home and in_scope(home, scope):
                add("remote_region", "pass", "Residence is within the stated remote region", proof)
            elif home:
                add("remote_region", "fail", f"Remote work is limited to {', '.join(scope)}; residence is {home}", proof)
        elif analysis.get("remote_worldwide_evidence") or re.search(r"worldwide|anywhere|global", job.location, re.I):
            add("remote_region", "pass", "Advertised as worldwide remote", analysis.get("remote_worldwide_evidence") or job.location)
        else:
            add("remote_region", "unclear", "Remote, but the permitted countries are not stated; remote does not mean worldwide")
    elif job.country:
        if job.country in authorized or (job.country == home and not authorized):
            add("work_authorization", "pass", f"Authorised to work in {job.country}")
        elif sponsorship == "no":
            add(
                "work_authorization",
                "fail",
                f"No authorisation for {job.country} and the employer does not sponsor",
                analysis.get("sponsorship_evidence", ""),
            )
        elif sponsorship == "yes":
            add(
                "work_authorization",
                "likely",
                "Sponsorship is offered; approval is not guaranteed",
                analysis.get("sponsorship_evidence", ""),
            )
        elif analysis.get("accepts_international_evidence"):
            add(
                "work_authorization",
                "unclear",
                f"Applications from abroad are accepted, but a work permit for {job.country} would still be needed",
                analysis["accepts_international_evidence"],
            )
        else:
            add("work_authorization", "unclear", f"No recorded authorisation for {job.country} and sponsorship is not mentioned")
        if home and job.country != home and preference.willing_to_relocate is False:
            add("relocation", "fail", "The role requires presence in another country and the candidate will not relocate")
    else:
        add("location", "unclear", "The work location could not be determined", job.location)

    if text := analysis.get("internal_circular_evidence"):
        add("audience", "manual", "Addressed to serving public officers; confirm that outside applicants may apply", text)

    required_in = analysis.get("work_authorization_countries", [])
    if required_in and not authorized & set(required_in):
        outcome = "likely" if sponsorship == "yes" else "fail"
        add(
            "stated_authorization",
            outcome,
            f"Requires authorisation to work in {', '.join(required_in)}",
            analysis.get("work_authorization_evidence", ""),
        )
    if text := analysis.get("citizenship_evidence"):
        named = set(countries_in(text))
        held = {c.upper() for c in preference.citizenships}
        if named and held:
            add("citizenship", "pass" if named & held else "fail", "Citizenship requirement", text)
        else:
            add("citizenship", "manual", "A citizenship requirement needs review", text)
    if text := analysis.get("clearance_evidence"):
        if not preference.security_clearances:
            add(
                "clearance",
                "fail" if re.search(r"must|required|active", text, re.I) else "manual",
                "Security clearance is mentioned and none is recorded",
                text,
            )
        else:
            add("clearance", "manual", "Confirm the held clearance satisfies the requirement", text)

    level = highest_degree(evidence)
    if (
        analysis.get("degree_mandatory")
        and analysis.get("degree_level") is not None
        and (level is None or level < analysis["degree_level"])
    ):
        add("education", "fail", "A mandatory education level is not evidenced", analysis.get("degree_evidence", ""))
    for requirement in analysis.get("requirements", []):
        if requirement["kind"] == "certification" and requirement["level"] == "mandatory" and requirement["term"] not in evidence.terms:
            add("certification", "fail", f"Mandatory certification or licence not held: {requirement['term']}", requirement["evidence"])
    for language in analysis.get("language_requirements", []):
        if language not in evidence.languages:
            add("language", "fail", f"Required language not recorded: {language}")
    if years := analysis.get("min_years"):
        if evidence.years + 1 < years:
            add("experience", "fail", f"Requires {years} years; profile shows {evidence.years}", analysis.get("years_evidence", ""))
        elif evidence.years < years:
            add("experience", "unclear", f"Slightly short of {years} years ({evidence.years})", analysis.get("years_evidence", ""))

    outcomes = {c["outcome"] for c in checks}
    status = (
        INELIGIBLE
        if "fail" in outcomes
        else MANUAL
        if "manual" in outcomes
        else UNCLEAR
        if "unclear" in outcomes
        else LIKELY
        if "likely" in outcomes
        else ELIGIBLE
    )
    return {"status": status, "checks": checks}
