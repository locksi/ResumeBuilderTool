"""Deterministic extraction of structured requirements from an (untrusted) job description."""

import re

from .taxonomy import CERTIFICATIONS, find_terms

ANALYSIS_VERSION = "2027.1"
MAX_PHRASES = 20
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


def analyze_job(title: str, description: str) -> dict:
    section = "unclear"
    requirements: list[dict] = []
    responsibilities: list[str] = []
    seen: dict[str, dict] = {}
    phrases: dict[str, dict] = {}
    rank = {"mandatory": 3, "preferred": 2, "desirable": 1, "unclear": 0}
    years = degree = None
    degree_text = years_text = ""
    degree_mandatory = False
    lines = [line.strip(" \t•*-–·") for line in description.splitlines()]
    for line in (line for line in lines if line):
        if kind := _heading(line):
            section = kind
            continue
        if section == "other":
            continue
        for sentence in re.split(r"(?<=[.;!?])\s+", line):
            if PREFERRED_CUE.search(sentence):
                level = "preferred"
            elif DESIRABLE_CUE.search(sentence):
                level = "desirable"
            elif MANDATORY_CUE.search(sentence) or section == "mandatory":
                level = "mandatory"
            elif section == "preferred":
                level = "preferred"
            else:
                level = "unclear"
            if section == "responsibility":
                responsibilities.append(sentence)
            elif level != "unclear":
                for phrase in requirement_phrases(sentence):
                    if len(phrases) < MAX_PHRASES and phrase.lower() not in phrases:
                        phrases[phrase.lower()] = {"term": phrase, "level": level, "evidence": sentence[:300], "kind": "phrase"}
            for term, surface in find_terms(sentence).items():
                if _negated(sentence, surface):
                    continue
                entry = {
                    "term": term,
                    "level": level,
                    "evidence": sentence[:300],
                    "kind": "certification" if term in CERTIFICATIONS else "skill",
                }
                if term not in seen or rank[level] > rank[seen[term]["level"]]:
                    seen[term] = entry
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
        r"(no|not|unable to|cannot|can't|will not|won't|don't|do not)[^.\n]{0,40}sponsor|sponsorship (is )?(not|unavailable)|without[^.\n]{0,30}sponsorship"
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
    salary = None
    if match := re.search(
        r"(?:(USD|CAD|GBP|EUR|JMD|US\$|C\$|J\$|\$|£|€))\s?(\d{2,3}(?:,\d{3})+|\d{2,3}k)\s*(?:-|–|to)?\s*(?:USD|CAD|US\$|C\$|J\$|\$|£|€)?\s?(\d{2,3}(?:,\d{3})+|\d{2,3}k)?",
        full,
        re.I,
    ):
        number = lambda v: int(v.lower().replace(",", "").replace("k", "000")) if v else None  # noqa: E731
        currency = {"US$": "USD", "C$": "CAD", "J$": "JMD", "$": "", "£": "GBP", "€": "EUR"}.get(match[1].upper(), match[1].upper())
        salary = {"min": number(match[2]), "max": number(match[3]) or number(match[2]), "currency": currency, "evidence": match[0]}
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
    deadline = re.search(
        r"(?:deadline|closing date|apply by|applications close)[:\s]*(\d{4}-\d{2}-\d{2}|\d{1,2} \w+ \d{4}|\w+ \d{1,2},? \d{4})", full, re.I
    )
    questions = [q.strip() for q in re.findall(r"[^.\n?]*\?", description) if len(q) > 20][:10]
    return {
        "version": ANALYSIS_VERSION,
        "title": title,
        "seniority": seniority,
        "requirements": requirements,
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
        "salary": salary,
        "deadline": deadline[1] if deadline else "",
        "screening_questions": questions,
    }
