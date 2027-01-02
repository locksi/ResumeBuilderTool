"""Deterministic resume parser.

Everything returned here is UNVERIFIED until the user reviews it. The parser never invents values:
each item keeps the source line it came from and a heuristic confidence.
"""

import datetime as dt
import re
from functools import cache
from pathlib import Path

SECTION_HEADINGS = {
    "summary": [
        "summary",
        "professional summary",
        "career summary",
        "profile",
        "professional profile",
        "personal statement",
        "objective",
        "career objective",
        "about",
        "about me",
    ],
    "experience": [
        "experience",
        "work experience",
        "professional experience",
        "employment",
        "employment history",
        "work history",
        "career history",
        "relevant experience",
        "work",
        "where ive worked",
        "career experience",
        "positions held",
    ],
    "military": ["military service", "military experience"],
    "volunteer": ["volunteer experience", "volunteering", "community service"],
    "education": ["education", "academic background", "education and training", "academic qualifications", "qualifications", "studies"],
    "certifications": [
        "certifications",
        "certificates",
        "licenses",
        "licences",
        "training",
        "professional development",
        "certifications and training",
        "licenses and certifications",
        "courses",
        "tickets and licences",
        "tickets and licenses",
        "accreditations",
        "professional certifications",
    ],
    "awards": ["awards", "honors", "honours", "medals", "awards and honors", "medals and honors"],
    "skills": [
        "skills",
        "technical skills",
        "core competencies",
        "key skills",
        "competencies",
        "technologies",
        "tools and technologies",
        "skills and abilities",
        "what im good at",
        "areas of expertise",
        "strengths",
    ],
    "projects": ["projects", "selected projects", "key projects", "personal projects"],
    "languages": ["languages"],
    "references": ["references", "referees"],
}
_LOOKUP = {alias: key for key, aliases in SECTION_HEADINGS.items() for alias in aliases}

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*\.?"
_DATE = rf"(?:{_MONTH}\s+\d{{4}}|\d{{1,2}}/\d{{4}}|\d{{4}}-\d{{2}}|(?:19|20)\d{{2}})"
DATE_RANGE = re.compile(rf"\b({_DATE})\s*(?:-|–|—|to|until)\s*({_DATE}|present|current|now|date)\b", re.I)
SINGLE_DATE = re.compile(rf"\b({_DATE})\b", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<![\w/])(\+?\(?\d[\d ()./-]{6,}\d)(?![\w/])")
URL = re.compile(r"(?:https?://)?(?:www\.)?(?:linkedin\.com|github\.com)/[\w./%-]+|https?://[^\s|,;]+", re.I)
BULLET = re.compile(r"^\s*(?:[•▪‣◦●*·]|-(?=\s)|–(?=\s)|\d{1,2}[.)](?=\s))\s*")
DEGREE = re.compile(
    r"\b(bachelor|master|doctor|ph\.?d|b\.?sc|m\.?sc|b\.?a\b|m\.?a\b|b\.?eng|m\.?eng|mba|associate|diploma|certificate in|a\.?s\b|a\.?a\.?s|csec|cape|high school|ged)\b",
    re.I,
)


def parse_date(text: str, end: bool = False) -> str | None:
    """Normalise to ISO YYYY-MM-DD. A bare year becomes Jan (start) or Dec (end)."""
    value = text.strip().lower().rstrip(".")
    month, year = None, None
    if match := re.fullmatch(rf"({_MONTH})\s+(\d{{4}})", value):
        month, year = MONTHS[match[1][:3]], int(match[2])
    elif match := re.fullmatch(r"(\d{1,2})/(\d{4})", value):
        month, year = int(match[1]), int(match[2])
    elif match := re.fullmatch(r"(\d{4})-(\d{2})", value):
        year, month = int(match[1]), int(match[2])
    elif match := re.fullmatch(r"(\d{4})", value):
        year, month = int(match[1]), 12 if end else 1
    if not year or not 1 <= (month or 0) <= 12:
        return None
    return dt.date(year, month, 1).isoformat()  # type: ignore[arg-type]


def heading_of(line: str) -> str | None:
    cleaned = re.sub(r"[^a-z& ]", "", line.lower()).replace("&", "and").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return _LOOKUP.get(cleaned) if len(line.strip()) <= 45 else None


def split_sections(text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {"header": []}
    current = "header"
    for raw in text.splitlines():
        line = raw.strip().lstrip("#").strip().strip("*_").strip() if raw.strip().startswith(("#", "**")) else raw.strip()
        if key := heading_of(line):
            current = key
            sections.setdefault(current, [])
            continue
        if line:
            sections.setdefault(current, []).append(line)
    return sections


def _trim(text: str) -> str:
    """Drop separators and stray brackets from the ends of a heading, keeping pairs such as "Acme (Jamaica)"."""
    while True:
        before = text
        text = re.sub(r"\(\s*\)", "", text).strip(" |,-–—")
        if text.startswith(")") or (text.startswith("(") and ")" not in text):
            text = text[1:]
        elif text.endswith("(") or (text.endswith(")") and "(" not in text):
            text = text[:-1]
        elif text.startswith("(") and text.endswith(")") and text.count("(") == 1:
            text = text[1:-1]
        if text == before:
            return text


def _split_title_employer(text: str) -> tuple[str, str]:
    for separator in (r"\s+[—–|]\s+", r"\s+-\s+", r"\s+at\s+", r",\s+"):
        parts = re.split(separator, text, maxsplit=1)
        if len(parts) == 2 and all(p.strip() for p in parts):
            return parts[0].strip(" ,|-"), parts[1].strip(" ,|-")
    return text.strip(" ,|-"), ""


@cache
def _title_words() -> frozenset[str]:
    lines = (Path(__file__).parent / "data_title_words.txt").read_text().splitlines()
    return frozenset(line for line in lines if line and not line.startswith("#")) | {
        "trainee",
        "intern",
        "apprentice",
        "volunteer",
        "labourer",
        "counsellor",
        "draughtsperson",
        "constable",
        "sergeant",
        "lead",
    }


def is_job_title(text: str) -> bool:
    """The last word of a job title is nearly always the name of an occupation ("Cabin Crew Member")."""
    words = re.findall(r"[a-z'-]+", re.sub(r"\(.*?\)|,.*$", "", text).lower())
    return any(w in _title_words() or w.rstrip("s") in _title_words() for w in words[-1:] + words[:1])


def _experience(lines: list[str], kind: str) -> list[dict]:
    """An entry is anchored on a date range; its heading is on that line or the one or two lines above."""
    anchors = [i for i, line in enumerate(lines) if not BULLET.match(line) and DATE_RANGE.search(line)]
    starts = []
    for position, i in enumerate(anchors):
        floor = anchors[position - 1] + 1 if position else 0
        remainder = _trim(DATE_RANGE.sub("", lines[i]))
        start = i
        if len(remainder) < 3 or (not _split_title_employer(remainder)[1] and i - 1 >= floor):
            while (
                start - 1 >= floor
                and i - start < 2
                and not BULLET.match(lines[start - 1])
                and not lines[start - 1].endswith(".")
                and len(lines[start - 1]) < 100
            ):
                start -= 1
                if _split_title_employer(lines[start])[1]:
                    break
        starts.append(start)
    entries = []
    for position, anchor in enumerate(anchors):
        start = starts[position]
        stop = starts[position + 1] if position + 1 < len(anchors) else len(lines)
        match = DATE_RANGE.search(lines[anchor])
        head = [lines[i] for i in range(start, anchor)] + [DATE_RANGE.sub("", lines[anchor])]
        head = [_trim(h) for h in head if _trim(h)]
        title, employer = _split_title_employer(head[0]) if head else ("", "")
        if not employer and len(head) > 1:
            employer = head[1]
            if is_job_title(employer) and not is_job_title(title):  # employer written first
                title, employer = employer, title
        location = ""
        if "|" in employer:
            employer, location = [p.strip() for p in employer.split("|", 1)]
        current = match[2].lower() in ("present", "current", "now", "date")  # type: ignore[index]
        bullets: list[str] = []
        for line in lines[anchor + 1 : stop]:
            if BULLET.match(line):
                bullets.append(BULLET.sub("", line))
            elif bullets and line[:1].islower():
                bullets[-1] += " " + line
            else:
                bullets.append(line)
        entries.append(
            {
                "title": title,
                "employer": employer,
                "location": location,
                "start_date": parse_date(match[1]),  # type: ignore[index]
                "end_date": None if current else parse_date(match[2], end=True),  # type: ignore[index]
                "is_current": current,
                "kind": kind,
                "bullets": bullets,
                "source_text": " / ".join(lines[start : anchor + 1]),
                "confidence": 0.85 if title and employer else 0.5,
            }
        )
    return entries


def _education(lines: list[str]) -> list[dict]:
    items: list[dict] = []
    for line in lines:
        text = BULLET.sub("", line)
        dates = SINGLE_DATE.findall(text)
        stripped = _trim(SINGLE_DATE.sub("", DATE_RANGE.sub("", text)))
        stripped = _trim(re.sub(r"\b(expected|in progress|present|current)\b", "", stripped, flags=re.I))
        if DEGREE.search(text):
            degree, institution = _split_title_employer(stripped)
            items.append(
                {
                    "degree": degree,
                    "institution": institution,
                    "end_date": parse_date(dates[-1], end=True) if dates else None,
                    "in_progress": bool(re.search(r"expected|in progress|present|current", text, re.I)),
                    "source_text": line,
                    "confidence": 0.85 if institution else 0.6,
                }
            )
        elif stripped and (not items or items[-1]["institution"]) and (dates or "," in stripped or re.search(r"\s[—–|]\s", stripped)):
            # No degree word, but a dated or "course, school" line under an education heading is still a qualification.
            degree, institution = _split_title_employer(stripped)
            items.append(
                {
                    "degree": degree,
                    "institution": institution,
                    "end_date": parse_date(dates[-1], end=True) if dates else None,
                    "in_progress": bool(re.search(r"expected|in progress|present|current", text, re.I)),
                    "source_text": line,
                    "confidence": 0.5,
                }
            )
        elif items and stripped and not items[-1]["institution"]:
            items[-1]["institution"] = stripped
            items[-1]["source_text"] += " / " + line
            if dates and not items[-1]["end_date"]:
                items[-1]["end_date"] = parse_date(dates[-1], end=True)
    return items


def _certifications(lines: list[str], kind: str) -> list[dict]:
    items = []
    for line in lines:
        text = BULLET.sub("", line)
        dates = SINGLE_DATE.findall(text)
        stripped = SINGLE_DATE.sub("", text)
        stripped = _trim(re.sub(r"\b(issued|expires?|valid (?:until|to))\b:?", "", stripped, flags=re.I))
        if len(stripped) < 2:
            continue
        name, issuer = _split_title_employer(stripped) if re.search(r"\s[—–|-]\s", stripped) else (stripped, "")
        expiry = re.search(rf"(?:expires?|valid (?:until|to)):?\s*({_DATE})", text, re.I)
        items.append(
            {
                "name": name,
                "issuer": issuer,
                "issued": parse_date(dates[0]) if dates and not (expiry and len(dates) == 1) else None,
                "expires": parse_date(expiry[1], end=True) if expiry else None,
                "kind": kind,
                "source_text": line,
                "confidence": 0.8,
            }
        )
    return items


def _skills(lines: list[str]) -> list[dict]:
    seen, items = set(), []
    joined: list[str] = []
    for line in lines:
        # A comma-separated list wrapped by the page: "…, Customer" / "service" is one skill.
        if joined and re.search(r"[,;]", joined[-1]) and line[:1].islower():
            joined[-1] += " " + line
        else:
            joined.append(line)
    for line in joined:
        text = BULLET.sub("", line)
        category = ""
        if ":" in text:
            category, text = [p.strip() for p in text.split(":", 1)]
        for name in re.split(r"[,;|•]|\s{3,}", text):
            name = name.strip(" .")
            if 1 < len(name) <= 60 and name.lower() not in seen:
                seen.add(name.lower())
                items.append({"name": name, "category": category, "source_text": line, "confidence": 0.8})
    return items


def parse_resume(text: str) -> dict:
    sections = split_sections(text)
    header = sections.get("header", [])
    head_text = "\n".join(header) or text[:600]
    email = EMAIL.search(head_text) or EMAIL.search(text)
    phone = next((m[1] for m in PHONE.finditer(head_text) if len(re.sub(r"\D", "", m[1])) >= 7 and not DATE_RANGE.search(m[1])), "")
    urls = [u.rstrip(".)") for u in URL.findall(head_text)]
    name = ""
    for line in header[:4]:
        candidate = re.split(r"\s*[|•]\s*", line)[0].strip()
        if (
            re.fullmatch(r"[A-Za-zÀ-ÿ.'’ -]{3,60}", candidate)
            and 1 < len(candidate.split()) <= 5
            and candidate.lower() not in ("curriculum vitae",)
        ):
            name = candidate.title() if candidate.isupper() else candidate
            break

    def link(domain):
        found = next((u for u in urls if domain in u.lower()), "")
        return found if not found or found.startswith("http") else "https://" + found

    employment = (
        _experience(sections.get("experience", []), "work")
        + _experience(sections.get("military", []), "military")
        + _experience(sections.get("volunteer", []), "volunteer")
    )
    if not employment:
        # An unfamiliar heading: dated entries outside the recognised sections are still offered for review.
        known = {line for key in ("education", "certifications", "skills", "languages", "references") for line in sections.get(key, [])}
        employment = _experience([s for raw in text.splitlines() if (s := raw.strip()) and s not in known], "work")
        for entry in employment:
            entry["confidence"] = 0.4
    return {
        "contact": {
            "full_name": name,
            "email": email[0] if email else "",
            "phone": phone.strip(),
            "linkedin_url": link("linkedin.com"),
            "github_url": link("github.com"),
        },
        "summary": " ".join(sections.get("summary", [])),
        "employment": employment,
        "education": _education(sections.get("education", [])),
        "certifications": _certifications(sections.get("certifications", []), "certification")
        + _certifications(sections.get("awards", []), "award"),
        "skills": _skills(sections.get("skills", [])),
        "languages": [
            {
                "name": s["name"].split("(")[0].split("-")[0].strip(),
                "level": (re.search(r"[(-]\s*([\w ]+)\)?$", s["name"]) or [None, ""])[1],
                "source_text": s["source_text"],
                "confidence": 0.8,
            }
            for s in _skills(sections.get("languages", []))
        ],
        "projects": [
            {"name": BULLET.sub("", line)[:160], "bullets": [], "source_text": line, "confidence": 0.5}
            for line in sections.get("projects", [])
        ],
        "sections_found": [k for k in sections if k != "header"],
    }


def find_conflicts(data: dict, candidate) -> list[dict]:
    """Compare parsed values with the existing master profile."""
    conflicts = []
    for field in ("full_name", "email", "phone"):
        new, old = data["contact"].get(field, ""), getattr(candidate, field)
        normalise = (lambda v: re.sub(r"\D", "", v)) if field == "phone" else str.lower
        if new and old and normalise(new) != normalise(old):
            conflicts.append({"type": "contact", "field": field, "existing": old, "incoming": new})
    existing = list(candidate.employment.all())
    for item in data["employment"]:
        for job in existing:
            if job.title.lower() == item["title"].lower() and job.employer.lower() == item["employer"].lower():
                old = (job.start_date and job.start_date.isoformat(), job.end_date and job.end_date.isoformat())
                new = (item["start_date"], item["end_date"])
                kind = "duplicate" if old == new else "date_conflict"
                conflicts.append({"type": kind, "field": f"{job.title} at {job.employer}", "existing": str(old), "incoming": str(new)})
        if item["start_date"] and item["end_date"] and item["end_date"] < item["start_date"]:
            conflicts.append(
                {"type": "invalid_dates", "field": item["title"], "existing": "", "incoming": f"{item['start_date']} > {item['end_date']}"}
            )
    return conflicts + overlapping_dates(data["employment"])


def overlapping_dates(employment: list[dict]) -> list[dict]:
    """Two paid roles held at once for more than a month. Often legitimate, so it is only raised for review."""
    roles = [
        e
        for e in employment
        if e.get("kind") == "work" and e["start_date"] and not re.search(r"\b(volunteer|intern|placement)\b", e["title"], re.I)
    ]

    def month(value: str | None) -> int:
        date = dt.date.fromisoformat(value) if value else dt.date.today()
        return date.year * 12 + date.month

    found = []
    for i, a in enumerate(roles):
        for b in roles[i + 1 :]:
            shared = min(month(a["end_date"]), month(b["end_date"])) - max(month(a["start_date"]), month(b["start_date"]))
            if shared > 1:
                found.append(
                    {
                        "type": "overlapping_dates",
                        "field": f"{a['title']} / {b['title']}",
                        "existing": "",
                        "incoming": f"both held for {shared} months",
                    }
                )
    return found
