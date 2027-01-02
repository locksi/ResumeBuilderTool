"""How a role can be worked and paid from, taken only from what the advertisement says."""

import re

from apps.ats_engine.job_analysis import REGIONS

from .eligibility import location_scope

EMPLOYER_OF_RECORD = re.compile(
    r"employer[- ]of[- ]record|\bvia (?:deel|oyster|remote\.com|papaya global)\b|\bthrough (?:an? )?EOR\b", re.I
)
CONTRACTOR = re.compile(r"independent contractor|\b1099\b|contractor (?:basis|agreement|role|position)|self-employed|freelance", re.I)
RELOCATION_REQUIRED = re.compile(
    r"(?:must|required to|need to|willing to) relocate|relocation (?:is )?required|relocation to \w+ (?:is )?(?:required|expected)", re.I
)
TIMEZONE = re.compile(
    r"(?:\b(?:UTC|GMT|EST|EDT|CST|PST|CET|Eastern|Pacific|Central European)\b[^.\n]{0,40}"
    r"(?:time ?zone|hours|overlap|working day)|(?:overlap|time ?zones?)[^.\n]{0,50}\b(?:UTC|GMT|EST|EDT|CST|PST|CET|Eastern|Pacific)\b|"
    r"\d\+? hours? (?:of )?overlap)",
    re.I,
)
PAY_LIMITED_TO = re.compile(
    r"(?:US|U\.S\.|United States|Canada|Canadian|UK)[- ](?:based )?(?:salary|pay|compensation)(?: range)?|"
    r"(?:salary|pay|compensation)(?: range)? (?:is |applies |shown )?(?:for|to|applies to) (?:candidates |employees |applicants )?"
    r"(?:in |based in |located in |hired in )?(?:the )?(?:US\b|U\.S\.|United States|Canada|UK\b)",
    re.I,
)


def _sentence(pattern: re.Pattern, text: str) -> str:
    match = pattern.search(text)
    if not match:
        return ""
    start = max(text.rfind("\n", 0, match.start()), text.rfind(". ", 0, match.start())) + 1
    end = min((i for i in (text.find("\n", match.end()), text.find(". ", match.end())) if i != -1), default=len(text))
    return text[start:end].strip(" .-•")[:200]


def classify(job) -> dict:
    """scope is onsite, worldwide, countries, region or unstated. Every other value is a quoted sentence or empty."""
    analysis, text = job.analysis or {}, job.description
    countries: list[str] = []
    if not job.is_remote:
        scope = "onsite"
    else:
        limits = analysis.get("remote_scope") or location_scope(job.location)
        if limits:
            scope = "region" if any(item in REGIONS for item in limits) else "countries"
            countries = list(limits)
        elif analysis.get("remote_worldwide_evidence") or re.search(r"worldwide|anywhere|global", job.location, re.I):
            scope = "worldwide"
        else:
            scope = "unstated"
    pay_limit = _sentence(PAY_LIMITED_TO, text)
    return {
        "scope": scope,
        "limited_to": countries,
        "timezone": _sentence(TIMEZONE, text),
        "employer_of_record": _sentence(EMPLOYER_OF_RECORD, text),
        "contractor": _sentence(CONTRACTOR, text),
        "relocation_required": _sentence(RELOCATION_REQUIRED, text),
        "sponsorship": analysis.get("sponsorship", "unknown"),
        "accepts_international": analysis.get("accepts_international_evidence", ""),
        "pay_limited_to": pay_limit,
        "pay_countries": location_scope(pay_limit) if pay_limit else [],
    }
