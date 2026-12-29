"""Screening question classification and answering. When in doubt, ask the user."""

import re

from django.utils import timezone

from apps.ats_engine.integrity import Evidence
from apps.ats_engine.job_analysis import countries_in
from apps.ats_engine.similarity import cosine
from apps.ats_engine.taxonomy import find_terms
from apps.candidates.models import TRUSTED_STATUSES

SENSITIVE = re.compile(
    r"disab|race\b|ethnic|gender|\bsex\b|sexual|religio|veteran|criminal|convict|felony|arrest|pregnan|marital|age\b|date of birth|medical|health|drug test|clearance|national origin|social security|passport number",
    re.I,
)
DECLARATION = re.compile(
    r"\bI (hereby )?(certify|declare|confirm|attest|acknowledge|agree|consent|authori[sz]e)|by (checking|submitting|ticking)|terms (and|&) conditions|privacy (policy|notice)",
    re.I,
)
NEGATION = re.compile(r"\b(not|no|never|without|unable|cannot|can't|don't)\b", re.I)


def normalise(question: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9+# ]", " ", question.lower()).split())[:500]


def _equivalent(a: str, b: str) -> float:
    """0 when the questions differ in polarity, country or technology, otherwise similarity."""
    if bool(NEGATION.search(a)) != bool(NEGATION.search(b)) or set(countries_in(a)) != set(countries_in(b)):
        return 0.0
    if set(find_terms(a)) != set(find_terms(b)):
        return 0.0
    return cosine(a, b)


def _yes_no(value: bool) -> str:
    return "Yes" if value else "No"


def from_facts(question: str, candidate, evidence: Evidence) -> tuple[str, str] | None:
    """Return (answer, evidence) only when recorded facts settle the question."""
    q = question.lower()
    preference = getattr(candidate, "preference", None)
    countries = countries_in(question)
    if NEGATION.search(q):
        return None
    if "sponsor" in q and preference and preference.requires_sponsorship is not None:
        if countries and all(c in preference.authorized_countries for c in countries):
            return "No", f"Recorded work authorisation: {', '.join(preference.authorized_countries)}"
        if not countries:
            return None
        return _yes_no(preference.requires_sponsorship), "Recorded sponsorship requirement"
    if re.search(r"(authori[sz]ed|eligible|legally (able|permitted|entitled)|right) to work", q):
        if preference and len(countries) == 1 and preference.authorized_countries:
            return _yes_no(
                countries[0] in preference.authorized_countries
            ), f"Recorded work authorisation: {', '.join(preference.authorized_countries)}"
        return None
    if "relocat" in q and preference and preference.willing_to_relocate is not None:
        return _yes_no(preference.willing_to_relocate), "Recorded relocation preference"
    if (
        re.search(r"(salary|compensation|pay).*(expect|requirement|desired)|(expected|desired) (salary|compensation|pay)", q)
        and preference
        and preference.preferred_salary
    ):
        return f"{preference.preferred_salary} {preference.salary_currency}", "Recorded salary preference"
    if (
        re.search(r"notice period|when (can|could) you start|availab(le|ility) to start|start date", q)
        and preference
        and preference.availability
    ):
        return preference.availability, "Recorded availability"
    if re.search(r"years.*experience|how (long|many years)", q):
        terms = list(find_terms(question))
        if len(terms) == 1:
            skill = next(
                (s for s in candidate.skills.filter(status__in=TRUSTED_STATUSES) if terms[0] in find_terms(s.name) and s.years is not None),
                None,
            )
            return (f"{skill.years:g}", f"Recorded years for {skill.name}") if skill else None
        if not terms and re.search(r"(total|overall|professional|work) experience", q):
            return f"{evidence.years:g}", "Computed from employment dates"
        return None
    if re.search(r"do you (have|hold)|are you (certified|licensed)|possess", q):
        terms = list(find_terms(question))
        held = {t for c in evidence.certifications for t in find_terms(c.name)}
        if len(terms) == 1 and terms[0] in held:
            return "Yes", f"Certification held: {terms[0]}"
    return None


def answer(question: str, candidate, evidence: Evidence | None = None) -> dict:
    """Classify and answer. An empty answer means a person must respond."""
    evidence = evidence or Evidence(candidate)
    result = {"question": question, "answer": "", "classification": "unknown", "evidence": ""}
    if DECLARATION.search(question):
        return {**result, "classification": "legal_declaration"}
    if SENSITIVE.search(question):
        return {**result, "classification": "sensitive"}
    today = timezone.now().date()
    stored = [
        a
        for a in candidate.screening_answers.all()
        if a.approved and a.status in TRUSTED_STATUSES and (not a.expires_at or a.expires_at >= today)
    ]
    key = normalise(question)
    for item in stored:
        if item.normalized == key:
            return {**result, "answer": item.answer, "classification": "exact", "evidence": item.evidence or "Approved answer"}
    best = max(stored, key=lambda a: _equivalent(question, a.question), default=None)
    similarity = _equivalent(question, best.question) if best else 0.0
    if similarity >= 0.85:
        return {**result, "answer": best.answer, "classification": "equivalent", "evidence": f"Approved answer to: {best.question}"}  # type: ignore[union-attr]
    if fact := from_facts(question, candidate, evidence):
        return {**result, "answer": fact[0], "classification": "from_facts", "evidence": fact[1]}
    if similarity >= 0.5:
        return {**result, "classification": "ambiguous", "evidence": f"Similar but not equivalent: {best.question}"}  # type: ignore[union-attr]
    return result
