"""Deterministic extraction of structured requirements from an (untrusted) job description."""

import re

from . import vacancy_facts
from .nlp.extract import Mention, extract
from .taxonomy import CERTIFICATIONS, find_spans, find_terms

ANALYSIS_VERSION = "2027.4"
MAX_PHRASES = 40
MAX_INVENTORY = 120
# Wording that introduces or closes a requirement without being part of it.
LEAD_IN = re.compile(
    r"^(?:requirements?|required|preferred|essential|desirable|advantageous|nice to have|bonus(?: points)?|bring|"
    r"(?:you|applicants|candidates)(?: will)? (?:need|have|bring|must(?: have| be)?)|must(?: have| be| know| hold)?|"
    r"we (?:want|need)|experience (?:in|with|of)|knowledge of|working knowledge of|familiarity with|exposure to|interest in|"
    r"able to(?: do)?|ability to|confident (?:in|with|administering)|comfortable (?:with|in)|competent in|skilled in|hands-on|"
    r"strong|good|solid|proven|careful|excellent|basic|some|accurate|strict|an?|the|with|and|or|also|both|deep|senior)\b[\s:,-]*",
    re.I,
)
TAIL = re.compile(
    r"\s*\b(?:(?:is|are) (?:strongly )?(?:required|preferred|desirable|essential|a plus|an? (?:advantage|asset|bonus)|nice to have)|"
    r"experience|skills?|knowledge|helps?|preferred|desirable|required)\b.*$",
    re.I,
)
GENERIC = {"experience", "years", "ability", "skill", "skills", "work", "job", "role", "candidate", "able", "people"}
HEADINGS = [
    (
        "mandatory",
        r"^(minimum |basic |required |essential |key )?(requirements?|qualifications?|skills?( required)?|criteria)\b|^must[- ]haves?|^what (you('| wi)ll )?(need|bring)|^you (have|are|bring)|^who you are|^essential",
    ),
    ("preferred", r"^(preferred|bonus|nice[- ]to[- ]haves?|desirable|advantageous|additional)\b|^bonus points|^it('|’)?s a plus|^pluses"),
    ("responsibility", r"^(key )?(responsibilities|duties|what you('| wi)ll do|the role|your role|job description|accountabilities)\b"),
    ("other", r"^(benefits|what we offer|about (us|the company)|perks|compensation|how to apply|equal opportunity)\b"),
]
MANDATORY_CUE = re.compile(r"\b(must|required|requires|mandatory|essential|minimum|at least|need to)\b", re.I)
PREFERRED_CUE = re.compile(r"\b(preferred|preferably|nice to have|a plus|bonus|advantage(ous)?|ideally)\b", re.I)
DESIRABLE_CUE = re.compile(r"\b(desirable|would be nice|helpful)\b", re.I)
YEARS = re.compile(
    r"(\d{1,2})\s*\+?\s*(?:-|to)?\s*(?:\d{1,2}\s*)?\+?\s*years?['’]?(?: of)?[^.;\n]{0,40}?experience|experience[^.;\n]{0,30}?(\d{1,2})\s*\+?\s*years",
    re.I,
)
DEGREE_LEVELS = [
    (4, r"\b(ph\.?d|doctorate)\b"),
    (3, r"\bmaster'?s?\b|\bm\.?sc\b|\bmba\b"),
    (2, r"\bbachelor'?s?\b|\bb\.?sc\b|\bundergraduate degree\b|\bdegree in\b"),
    (1, r"\bassociate'?s? degree\b|\bdiploma\b"),
    (0, r"\bhigh school\b|\bsecondary (school|education)\b|\bcsec\b|\bged\b"),
]
COUNTRY_NAMES = {
    "jamaica": "JM",
    "canada": "CA",
    "united states": "US",
    "usa": "US",
    "u.s.": "US",
    "us": "US",
    "united kingdom": "GB",
    "uk": "GB",
    "trinidad and tobago": "TT",
    "trinidad": "TT",
    "barbados": "BB",
    "bahamas": "BS",
    "guyana": "GY",
    "belize": "BZ",
    "saint lucia": "LC",
    "antigua": "AG",
    "dominica": "DM",
    "grenada": "GD",
    "saint kitts": "KN",
    "st. kitts": "KN",
    "saint vincent": "VC",
    "st. vincent": "VC",
    "st. lucia": "LC",
    "suriname": "SR",
    "haiti": "HT",
    "ireland": "IE",
    "germany": "DE",
    "france": "FR",
    "netherlands": "NL",
    "spain": "ES",
    "portugal": "PT",
    "poland": "PL",
    "india": "IN",
    "australia": "AU",
    "new zealand": "NZ",
    "brazil": "BR",
    "mexico": "MX",
    "singapore": "SG",
    "japan": "JP",
}
REGIONS = {
    "CARIBBEAN": set("AG BS BB BZ DM DO GD GY HT JM KY LC KN VC SR TT".split()),
    "CARICOM": {"AG", "BS", "BB", "BZ", "DM", "GD", "GY", "HT", "JM", "MS", "LC", "KN", "VC", "SR", "TT"},
    "EU": {
        "AT",
        "BE",
        "BG",
        "HR",
        "CY",
        "CZ",
        "DK",
        "EE",
        "FI",
        "FR",
        "DE",
        "GR",
        "HU",
        "IE",
        "IT",
        "LV",
        "LT",
        "LU",
        "MT",
        "NL",
        "PL",
        "PT",
        "RO",
        "SK",
        "SI",
        "ES",
        "SE",
    },
    "LATAM": {"AR", "BO", "BR", "CL", "CO", "CR", "CU", "DO", "EC", "SV", "GT", "HN", "MX", "NI", "PA", "PY", "PE", "UY", "VE"},
    "NORTH AMERICA": {"US", "CA", "MX"},
    "AMERICAS": set("US CA MX AR BO BR CL CO CR DO EC SV GT HN NI PA PY PE UY VE JM TT BB BS GY BZ".split()),
}


def countries_in(text: str) -> list[str]:
    lowered = text.lower()
    found = []
    for name, code in COUNTRY_NAMES.items():
        flags = 0
        haystack, needle = (text, name.upper()) if name in ("us", "uk") else (lowered, name)
        if re.search(rf"(?<![A-Za-z]){re.escape(needle)}(?![A-Za-z])", haystack, flags) and code not in found:
            found.append(code)
    return found


def _heading(line: str) -> str | None:
    text = line.strip().strip("#*:– ").strip()
    if not text or len(text) > 60 or text.endswith("."):
        return None
    for kind, pattern in HEADINGS:
        if re.search(pattern, text, re.I):
            return kind
    return None


def _negated(sentence: str, surface: str) -> bool:
    """'Java is not required' and 'no Java experience needed' must not create a requirement."""
    term = re.escape(surface)
    after = rf"{term}[^,;.]{{0,40}}\bnot (required|necessary|needed|essential)"
    before = rf"\bno {term}\b[^,;.]{{0,30}}(required|needed|necessary)"
    return bool(re.search(f"{after}|{before}", sentence, re.I))


def requirement_phrases(sentence: str) -> list[str]:
    """Wording in a requirement line that the skill list does not know. Kept verbatim so a person can judge it."""
    phrases = []
    for part in re.split(r"[;,:]| and | as well as | plus ", sentence.strip(" .")):
        text = part.strip(" .()")
        while (shorter := LEAD_IN.sub("", text, count=1)) != text:
            text = shorter
        text = TAIL.sub("", text).strip(" .()-")
        words = text.split()
        if not 1 <= len(words) <= 6 or re.search(r"\d|\byou\b|\bwe\b|\bno\b|\bnot\b", text, re.I):
            continue
        meaningful = [w for w in words if len(w) > 2 and w.lower() not in GENERIC]
        if meaningful and not find_terms(text):
            phrases.append(text)
    return phrases


def level_of(sentence: str, section: str) -> str:
    if PREFERRED_CUE.search(sentence):
        return "preferred"
    if DESIRABLE_CUE.search(sentence):
        return "desirable"
    if MANDATORY_CUE.search(sentence) or section == "mandatory":
        return "mandatory"
    return "preferred" if section == "preferred" else "unclear"


def _units(description: str):
    """(section, sentence, level) for every sentence that describes the role or the person."""
    section = "unclear"
    for line in (raw.strip(" \t•*-–·") for raw in description.splitlines()):
        if not line:
            continue
        if kind := _heading(line):
            section = kind
        elif section != "other":
            for sentence in re.split(r"(?<=[.;!?])\s+", line):
                if sentence.strip():
                    yield section, sentence, level_of(sentence, section)


def trim_phrase(text: str) -> str:
    """'Strong experience with Kafka streams' -> 'Kafka streams'."""
    while (shorter := LEAD_IN.sub("", text, count=1)) != text:
        text = shorter
    return TAIL.sub("", text).strip(" .,;:()-") or text.strip(" .,;:()-")


def _phrase_from(mention: Mention, sentence: str) -> str:
    """The part of a model mention worth listing as a requirement, or '' when a listed term already covers it."""
    text = trim_phrase(mention.text)
    words = [w for w in re.findall(r"[A-Za-z][\w+#.'-]*", text) if len(w) > 2 and w.lower() not in GENERIC]
    if not words or len(text.split()) > 9 or re.search(r"\byou\b|\bwe\b|\bour\b", text, re.I):
        return ""
    known = {w.lower() for start, end, _ in find_spans(text) for w in text[start:end].split()}
    return text if [w for w in words if w.lower() not in known] else ""


def analyze_job(title: str, description: str) -> dict:
    requirements: list[dict] = []
    responsibilities: list[str] = []
    seen: dict[str, dict] = {}
    phrases: dict[str, dict] = {}
    inventory: dict[tuple[str, str], dict] = {}
    rank = {"mandatory": 3, "preferred": 2, "desirable": 1, "unclear": 0}
    years = degree = None
    degree_text = years_text = ""
    degree_mandatory = False
    units = list(_units(description))
    for (section, sentence, level), mentions in zip(units, extract([u[1] for u in units]), strict=True):
        written: list[str] = []
        if section == "responsibility":
            responsibilities.append(sentence)
        elif level != "unclear":
            written = requirement_phrases(sentence)
            for phrase in written:
                if len(phrases) < MAX_PHRASES and phrase.lower() not in phrases:
                    phrases[phrase.lower()] = {
                        "term": phrase,
                        "level": level,
                        "evidence": sentence[:300],
                        "kind": "phrase",
                        "category": "skill",
                    }
        for term, surface in find_terms(sentence).items():
            if _negated(sentence, surface):
                continue
            certificate = term in CERTIFICATIONS
            entry = {
                "term": term,
                "level": level,
                "evidence": sentence[:300],
                "kind": "certification" if certificate else "skill",
                "category": "certification" if certificate else "technology",
            }
            if term not in seen or rank[level] > rank[seen[term]["level"]]:
                seen[term] = entry
        listed = [(start, end) for start, end, _ in find_spans(sentence)]
        for mention in mentions:
            # "Office" inside "Microsoft Office" is a fragment of a name already listed, not another requirement.
            part = any(s <= mention.start and mention.end <= e and (s, e) != (mention.start, mention.end) for s, e in listed)
            if part:
                continue
            key = (mention.name.lower(), mention.kind)
            if key not in inventory and len(inventory) < MAX_INVENTORY:
                inventory[key] = {
                    "text": mention.text,
                    "name": mention.name,
                    "kind": mention.kind,
                    "level": "negated" if mention.negated else level,
                    "section": section,
                    "sources": mention.sources,
                    "evidence": sentence[:300],
                }
            if mention.negated or mention.sources[0] == "list" or mention.kind in ("occupation", "domain", "experience"):
                continue
            # A duty is not a requirement; a named tool, subject or qualification is, wherever it appears.
            if mention.kind == "skill" and (level == "unclear" or section == "responsibility"):
                continue
            phrase = _phrase_from(mention, sentence)
            if not phrase or any(phrase.lower() in w.lower() or w.lower() in phrase.lower() for w in written):
                continue
            if phrase.lower() not in phrases and len(phrases) < MAX_PHRASES:
                phrases[phrase.lower()] = {
                    "term": phrase,
                    "level": level,
                    "evidence": sentence[:300],
                    "kind": "phrase",
                    "category": mention.kind,
                }
        if (match := YEARS.search(sentence)) and level not in ("preferred", "desirable"):
            value = int(match[1] or match[2])
            if years is None or value > years:
                years, years_text = value, sentence[:300]
        for rank_level, pattern in DEGREE_LEVELS:
            if re.search(pattern, sentence, re.I) and (degree is None or level == "mandatory"):
                equivalent = re.search(r"or equivalent|equivalent (practical )?experience", sentence, re.I)
                degree, degree_text = rank_level, sentence[:300]
                degree_mandatory = level == "mandatory" and not equivalent
                break
    requirements = [*seen.values(), *phrases.values()]
    full = f"{title}\n{description}"

    def evidence(pattern):
        match = re.search(rf"[^.\n]*(?:{pattern})[^.\n]*", full, re.I)
        return match[0].strip()[:300] if match else ""

    no_sponsor = evidence(
        r"(no|not|unable to|cannot|can't|will not|won't|don't|do not)[^.\n]{0,40}sponsor|sponsorship (is )?(not|unavailable)|without[^.\n]{0,30}sponsorship|do not apply if you are not authori[sz]ed to work"
    )
    yes_sponsor = "" if no_sponsor else evidence(r"(visa )?sponsorship (is )?(available|offered|provided)|(we|will) sponsor")
    authorization = evidence(r"(authori[sz]ed|authori[sz]ation|legally (entitled|permitted)|right) to work")
    remote_scope, remote_evidence = [], ""
    worldwide = evidence(r"(work from )?anywhere in the world|worldwide|globally remote|remote[^.\n]{0,20}(global|any country)")
    for pattern in (
        r"(must|need to) (be )?(located|reside|based|live)[^.\n]*",
        r"remote[^.\n]{0,25}(within|in|from|\(|-|–|,)[^.\n]*",
        r"only (open|available) to (candidates|applicants|residents)[^.\n]*",
    ):
        if text := evidence(pattern):
            scope = countries_in(text) + [
                r for r in REGIONS if r.lower() in text.lower() or (r == "EU" and re.search(r"\bEU\b|Europe", text))
            ]
            if scope:
                remote_scope, remote_evidence = scope, text
                break
    employment = [
        kind
        for kind, pattern in (
            ("full_time", r"full[- ]time"),
            ("part_time", r"part[- ]time"),
            ("contract", r"\bcontract(or)?\b|fixed[- ]term"),
            ("internship", r"\bintern(ship)?\b"),
        )
        if re.search(pattern, full, re.I)
    ]
    seniority = next(
        (
            s
            for s, p in (
                ("intern", r"\bintern\b"),
                ("entry", r"\b(junior|entry[- ]level|graduate|trainee)\b"),
                ("lead", r"\b(lead|principal|staff|head|director)\b"),
                ("senior", r"\b(senior|sr\.?)\b"),
                ("manager", r"\bmanager\b"),
            )
            if re.search(p, title, re.I)
        ),
        "mid",
    )
    questions = [q.strip() for q in re.findall(r"[^.\n?]*\?", description) if len(q) > 20][:10]
    return {
        "version": ANALYSIS_VERSION,
        "title": title,
        "seniority": seniority,
        "requirements": requirements,
        "skills": list(inventory.values()),
        "responsibilities": responsibilities[:40],
        "min_years": years,
        "years_evidence": years_text,
        "degree_level": degree,
        "degree_evidence": degree_text,
        "degree_mandatory": degree_mandatory,
        "sponsorship": "no" if no_sponsor else "yes" if yes_sponsor else "unknown",
        "sponsorship_evidence": no_sponsor or yes_sponsor,
        "work_authorization_evidence": authorization,
        "work_authorization_countries": countries_in(authorization),
        "remote_worldwide_evidence": worldwide,
        "remote_scope": remote_scope,
        "remote_scope_evidence": remote_evidence,
        "clearance_evidence": evidence(r"security clearance|secret clearance|ts/sci|polygraph"),
        "citizenship_evidence": evidence(r"(must be|only) (a )?[\w ]{0,20}citizens?|citizenship (is )?required"),
        "language_requirements": [
            name
            for name in ("French", "Spanish", "German", "Portuguese", "Mandarin", "Dutch")
            if re.search(
                rf"(fluen\w+|proficien\w+|native)[^.\n]{{0,30}}{name}|{name}[^.\n]{{0,30}}(fluen\w+|required|mandatory)", full, re.I
            )
        ],
        "employment_types": employment,
        "salary": vacancy_facts.salary(full),
        "deadline": vacancy_facts.deadline(full),
        "accepts_international_evidence": evidence(
            r"with or without a valid[^.\n]{0,20}work permit|international (applicants|candidates) (are )?welcome"
        ),
        "internal_circular_evidence": evidence(r"officers in their (ministr|department)"),
        "screening_questions": questions,
    }
