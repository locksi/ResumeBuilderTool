"""Loads the hand-written evaluation set and renders its resumes in layouts the application did not produce."""

import datetime as dt
import io
import re
from dataclasses import dataclass, field
from html import escape
from pathlib import Path

from docx import Document as Docx

DATA = Path(__file__).resolve().parent.parent / "fixtures" / "ats_eval"
MARK = re.compile(r"\[\[(.+?)\]\]|\{\{(.+?)\}\}")
LAYOUTS = [
    "classic-pdf",
    "caps-inline-pdf",
    "two-column-pdf",
    "at-employer-docx",
    "employer-first-txt",
    "table-pdf",
    "odd-headings-pdf",
    "page-header-docx",
    "paragraphs-years-pdf",
    "skills-table-docx",
]


@dataclass
class Resume:
    family: str
    industry: str
    name: str
    level: str
    index: int
    summary: str = ""
    jobs: list = field(default_factory=list)
    education: list = field(default_factory=list)
    credentials: list = field(default_factory=list)
    skills: list = field(default_factory=list)
    supported: list = field(default_factory=list)
    unsupported: list = field(default_factory=list)
    problem: str = ""

    @property
    def email(self) -> str:
        return re.sub(r"[^a-z]+", ".", self.name.lower()).strip(".") + "@example.com"

    @property
    def phone(self) -> str:
        return f"+1 876 555 {100 + self.index:04d}"

    @property
    def layout(self) -> str:
        return LAYOUTS[self.index % len(LAYOUTS)]


@dataclass
class Vacancy:
    family: str
    industry: str
    title: str
    company: str
    location: str
    level: str
    text: str = ""
    spans: list = field(default_factory=list)  # (start, end, required, credential key)


def _mark_up(raw: str) -> tuple[str, list]:
    out, spans, last = "", [], 0
    for match in MARK.finditer(raw):
        out += raw[last : match.start()]
        inner, key = match[1] or match[2], ""
        if inner.startswith("!"):
            key, inner = inner[1:].split("|", 1)
        spans.append((len(out), len(out) + len(inner), match[1] is not None, key))
        out += inner
        last = match.end()
    return out + raw[last:], spans


def load(split: str) -> tuple[list[Resume], list[Vacancy]]:
    resumes: list[Resume] = []
    vacancies: list[Vacancy] = []
    family = industry = ""
    current: Resume | Vacancy | None = None
    buffer: list[str] = []

    def close():
        if isinstance(current, Vacancy):
            current.text, current.spans = _mark_up("\n".join(buffer).strip())
        buffer.clear()

    offset = 0 if split == "dev" else 55
    for line in (DATA / f"{split}.txt").read_text().splitlines():
        kind, _, rest = line.partition("|")
        if kind in ("F", "R", "J"):
            close()
        if kind == "F":
            family, industry, current = *rest.split("|"), None
        elif kind == "R":
            name, level = rest.split("|")
            current = Resume(family, industry, name, level, offset + len(resumes))
            resumes.append(current)
        elif kind == "J":
            current = Vacancy(family, industry, *rest.split("|"))
            vacancies.append(current)
        elif isinstance(current, Vacancy):
            buffer.append(line)
        elif isinstance(current, Resume):
            if line.startswith("-"):
                current.jobs[-1]["bullets"].append(line[1:].strip())
            elif kind == "S":
                current.summary = rest
            elif kind == "W":
                title, employer, start, end = rest.split("|")
                current.jobs.append(
                    {"title": title, "employer": employer, "start": start, "end": "" if end == "present" else end, "bullets": []}
                )
            elif kind == "E":
                degree, institution, year = rest.split("|")
                current.education.append({"degree": degree, "institution": institution, "year": year})
            elif kind == "C":
                key, name, issuer, year = rest.split("|")
                current.credentials.append({"key": key, "name": name, "issuer": issuer, "year": year})
            elif kind == "K":
                current.skills = [s.strip() for s in rest.split(",")]
            elif kind == "OK":
                current.supported.append(rest)
            elif kind == "NO":
                current.unsupported.append(rest)
            elif kind == "P":
                current.problem = rest
    close()
    return resumes, vacancies


# ---- rendering ----
def _date(value: str, style: str) -> str:
    if not value:
        return "Present"
    day = dt.date.fromisoformat(value + "-01")
    return {"short": f"{day:%b %Y}", "slash": f"{day:%m/%Y}", "long": f"{day:%B %Y}", "iso": f"{day:%Y-%m}", "year": f"{day:%Y}"}[style]


def date_style(layout: str) -> str:
    return {"caps-inline-pdf": "slash", "employer-first-txt": "long", "at-employer-docx": "iso", "paragraphs-years-pdf": "year"}.get(
        layout, "short"
    )


def _contact(r: Resume) -> str:
    return f"{r.email} | {r.phone}"


def _credential(c: dict) -> str:
    return f"{c['name']} — {c['issuer']}, {c['year']}"


def _education(e: dict) -> str:
    return f"{e['degree']}, {e['institution']}, {e['year']}"


def _blocks(r: Resume, headings: dict) -> list[tuple[str, str, list[str]]]:
    """(section key, heading, lines) for the simple sections."""
    return [
        ("summary", headings["summary"], [r.summary]),
        ("education", headings["education"], [_education(e) for e in r.education]),
        ("credentials", headings["credentials"], [_credential(c) for c in r.credentials]),
        ("skills", headings["skills"], [", ".join(r.skills)]),
    ]


STANDARD = {
    "summary": "Summary",
    "experience": "Work Experience",
    "education": "Education",
    "credentials": "Certifications",
    "skills": "Skills",
}
ODD = {
    "summary": "About",
    "experience": "Where I've Worked",
    "education": "Studies",
    "credentials": "Tickets & Licences",
    "skills": "What I'm Good At",
}


def _job_lines(job: dict, layout: str) -> list[str]:
    style = date_style(layout)
    start, end = _date(job["start"], style), _date(job["end"], style)
    if layout == "caps-inline-pdf":
        return [f"{job['title']}, {job['employer']}  {start} - {end}"]
    if layout == "at-employer-docx":
        return [f"{job['title']} at {job['employer']} ({start} to {end})"]
    if layout == "employer-first-txt":
        return [job["employer"], job["title"], f"{start} - {end}"]
    return [f"{job['title']} — {job['employer']}", f"{start} – {end}"]


def _html(r: Resume) -> str:
    layout = r.layout
    headings = ODD if layout == "odd-headings-pdf" else STANDARD
    if layout == "caps-inline-pdf":
        headings = {k: v.upper() for k, v in STANDARD.items()} | {"experience": "PROFESSIONAL EXPERIENCE"}

    def section(title, lines):
        return f"<h2>{escape(title)}</h2>" + "".join(f"<p>{escape(line)}</p>" for line in lines) if any(lines) else ""

    jobs = ""
    for job in r.jobs:
        head = _job_lines(job, layout)
        if layout == "table-pdf":
            dates = head[-1]
            bullets = "<br>".join(escape("• " + b) for b in job["bullets"])
            jobs += (
                f"<table style='width:100%'><tr><td style='width:28%;vertical-align:top'>{escape(dates)}</td>"
                f"<td>{escape(head[0])}<br>{bullets}</td></tr></table>"
            )
        elif layout == "paragraphs-years-pdf":
            jobs += "".join(f"<p>{escape(h)}</p>" for h in head) + f"<p>{escape('. '.join(job['bullets']))}.</p>"
        else:
            jobs += "".join(f"<p><b>{escape(h)}</b></p>" for h in head)
            jobs += "<ul>" + "".join(f"<li>{escape(b)}</li>" for b in job["bullets"]) + "</ul>"
    experience = f"<h2>{escape(headings['experience'])}</h2>{jobs}"
    top = f"<h1>{escape(r.name)}</h1><p>{escape(_contact(r))}</p>"
    blocks = {key: section(title, lines) for key, title, lines in _blocks(r, headings)}
    style = "<style>body{font:10pt sans-serif}h1{font-size:18pt}h2{font-size:12pt}p{margin:2px 0}</style>"
    if layout == "two-column-pdf":
        side = blocks["skills"] + blocks["education"] + blocks["credentials"]
        return (
            f"{style}{top}<div style='display:flex;gap:24px'><div style='width:32%'>{side}</div>"
            f"<div style='width:66%'>{blocks['summary']}{experience}</div></div>"
        )
    return style + top + blocks["summary"] + experience + blocks["education"] + blocks["credentials"] + blocks["skills"]


def _docx(r: Resume) -> bytes:
    layout = r.layout
    document = Docx()
    if layout == "page-header-docx":
        header = document.sections[0].header
        header.paragraphs[0].text = r.name
        header.add_paragraph(_contact(r))
    else:
        document.add_heading(r.name, 0)
        document.add_paragraph(_contact(r))
    headings = STANDARD | {"experience": "Professional Experience"}
    blocks = _blocks(r, headings)

    def section(key, title, lines):
        if not any(lines):
            return
        document.add_heading(title, 1)
        if key == "skills" and layout == "skills-table-docx":
            table = document.add_table(rows=(len(r.skills) + 1) // 2, cols=2)
            for i, skill in enumerate(r.skills):
                table.cell(i // 2, i % 2).text = skill
            return
        for line in lines:
            document.add_paragraph(line)

    section(*blocks[0])
    document.add_heading(headings["experience"], 1)
    for job in r.jobs:
        for line in _job_lines(job, layout):
            document.add_paragraph(line)
        for bullet in job["bullets"]:
            document.add_paragraph(bullet, style="List Bullet")
    for block in blocks[1:]:
        section(*block)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def _txt(r: Resume) -> str:
    out = [r.name, _contact(r), "", "PROFILE", r.summary, "", "EMPLOYMENT HISTORY"]
    for job in r.jobs:
        out += [*_job_lines(job, r.layout), *[f"- {b}" for b in job["bullets"]], ""]
    for title, lines in (
        ("EDUCATION", [_education(e) for e in r.education]),
        ("CERTIFICATIONS", [_credential(c) for c in r.credentials]),
        ("SKILLS", [", ".join(r.skills)]),
    ):
        if any(lines):
            out += [title, *lines, ""]
    return "\n".join(out)


def render(r: Resume) -> tuple[str, bytes]:
    from apps.resumes.render import html_to_pdf

    if r.layout.endswith("pdf"):
        return "pdf", html_to_pdf(_html(r))
    if r.layout.endswith("docx"):
        return "docx", _docx(r)
    return "txt", _txt(r).encode()
