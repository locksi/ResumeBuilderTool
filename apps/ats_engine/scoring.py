"""Internal ATS compatibility estimate. Not an employer's score and not a guarantee of anything."""

import re

from apps.resumes.schema import ResumeContent

from .requirements import met
from .similarity import cosine, tokens
from .taxonomy import count_term, find_terms

SCORING_VERSION = "2026.1"
DEFAULT_WEIGHTS = {"parsing": 20, "required_keywords": 25, "preferred_keywords": 10, "semantic": 20, "experience": 15, "education": 10}
DISCLAIMER = "Internal estimate from deterministic checks. It is not a verified employer ATS score and does not guarantee passing any screening system."
ACTION_VERBS = set(
    "managed led built designed deployed maintained configured automated reduced improved increased coordinated supervised trained developed implemented administered resolved monitored delivered created organised organized prepared processed handled supported planned migrated installed documented conducted operated tracked assisted performed established contributed analysed analyzed streamlined secured scheduled maintain manage".split()
)


def evidence_text(content: ResumeContent) -> str:
    return content.plain_text() + "\n" + content.header.headline


def readability(content: ResumeContent) -> int:
    bullets = [b for s in content.sections for i in s.items for b in i.bullets]
    if not bullets:
        return 50
    good_length = sum(5 <= len(b.split()) <= 32 for b in bullets) / len(bullets)
    action = sum(b.split()[0].lower().strip(",.") in ACTION_VERBS for b in bullets if b.split()) / len(bullets)
    return round(100 * (0.6 * good_length + 0.4 * action))


def stuffing(content: ResumeContent) -> list[str]:
    text = content.plain_text()
    words = max(len(text.split()), 1)
    flagged = []
    for term in find_terms(text):
        n = count_term(text, term)
        if n > 8 or (n > 5 and n / words > 0.03):
            flagged.append(f"{term} appears {n} times")
    keywords = [k.lower() for s in content.sections for k in s.keywords]
    flagged += [f"Duplicate keyword: {k}" for k in sorted({k for k in keywords if keywords.count(k) > 1})]
    return flagged


def _coverage(requirements: list[dict], present: set[str], stems: set[str]) -> tuple[float | None, list[str], list[str]]:
    if not requirements:
        return None, [], []
    matched = [r["term"] for r in requirements if met(r, present, stems)]
    missing = [r["term"] for r in requirements if not met(r, present, stems)]
    return 100 * len(matched) / len(requirements), matched, missing


def semantic_score(job: dict, content: ResumeContent) -> float | None:
    duties = job.get("responsibilities") or [r["evidence"] for r in job.get("requirements", [])]
    statements = [b for s in content.sections for i in s.items for b in [*i.bullets, i.title]] + [
        s.text for s in content.sections if s.text
    ]
    if not duties or not statements:
        return None
    best = [max(cosine(duty, statement) for statement in statements) for duty in duties]
    # A cosine of 0.5 between a duty and a bullet is already a strong match for short texts.
    return round(100 * sum(min(b / 0.5, 1.0) for b in best) / len(best), 1)


def score(
    content: ResumeContent,
    job: dict,
    parsing_issues: list[dict],
    candidate_years: float,
    degree_level: int | None,
    weights: dict | None = None,
) -> dict:
    from .document_checks import parsing_score

    weights = weights or DEFAULT_WEIGHTS
    text = evidence_text(content)
    present = set(find_terms(text))
    stems = set(tokens(text))
    required = [r for r in job["requirements"] if r["level"] == "mandatory"]
    preferred = [r for r in job["requirements"] if r["level"] != "mandatory"]
    req_score, req_hit, req_miss = _coverage(required, present, stems)
    pref_score, pref_hit, pref_miss = _coverage(preferred, present, stems)
    experience = None
    if job.get("min_years"):
        experience = min(100.0, 100 * candidate_years / job["min_years"])
    certs = [r["term"] for r in job["requirements"] if r["kind"] == "certification"]
    education_parts = []
    if job.get("degree_level") is not None:
        education_parts.append(100.0 if degree_level is not None and degree_level >= job["degree_level"] else 0.0)
    if certs:
        education_parts.append(100 * sum(c in present for c in certs) / len(certs))
    categories = {
        "parsing": parsing_score(parsing_issues),
        "required_keywords": req_score,
        "preferred_keywords": pref_score,
        "semantic": semantic_score(job, content),
        "experience": experience,
        "education": sum(education_parts) / len(education_parts) if education_parts else None,
    }
    # Categories the job says nothing about are excluded and the other weights rescaled.
    applicable = {k: v for k, v in categories.items() if v is not None}
    total_weight = sum(weights[k] for k in applicable)
    overall = round(sum(v * weights[k] for k, v in applicable.items()) / total_weight, 1) if total_weight else 0.0
    stuffed = stuffing(content)
    if stuffed:
        overall = round(max(0.0, overall - min(15, 5 * len(stuffed))), 1)
    blocking = [i["message"] for i in parsing_issues if i["severity"] == "critical"]
    return {
        "version": SCORING_VERSION,
        "overall": overall,
        "weights": weights,
        "categories": {k: (round(v, 1) if v is not None else None) for k, v in categories.items()},
        "not_applicable": [k for k, v in categories.items() if v is None],
        "matched_required": req_hit,
        "missing_required": req_miss,
        "matched_preferred": pref_hit,
        "missing_preferred": pref_miss,
        "readability": readability(content),
        "keyword_stuffing": stuffed,
        "issues": parsing_issues,
        "blocking": blocking,
        "disclaimer": DISCLAIMER,
    }


def normalise_bullet(text: str) -> str:
    return re.sub(r"\W+", " ", text).strip().lower()
