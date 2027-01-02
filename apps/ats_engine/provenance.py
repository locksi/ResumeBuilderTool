"""Where each claim in a resume comes from: the profile record that supports it, or nothing."""

from apps.resumes.builder import month
from apps.resumes.schema import ResumeContent

from .integrity import CLEARANCE, DURATION, NUMBER, PEOPLE_MANAGEMENT, Evidence, statement_problems
from .similarity import tokens
from .taxonomy import canonical_of, find_terms


def _source(kind: str, record, text: str) -> dict:
    return {"kind": kind, "id": str(record.pk) if record is not None else "", "text": text[:300]}


def supporting_lines(evidence: Evidence) -> list[tuple[str, object, str]]:
    """Every profile statement with the record it belongs to."""
    lines: list[tuple[str, object, str]] = []
    for job in evidence.jobs:
        lines.append(("employment", job, f"{job.title} at {job.employer}"))
        lines += [("employment", job, bullet) for bullet in job.bullets]
    for edu in evidence.education:
        lines.append(("education", edu, f"{edu.degree}, {edu.institution}"))
    for cert in [*evidence.certifications, *evidence.unheld_certifications]:
        lines.append(("certification", cert, f"{cert.name} ({cert.standing().replace('_', ' ')})"))
    for project in evidence.projects:
        lines += [("project", project, line) for line in [project.name, *project.bullets]]
    lines += [("skill", None, f"Listed skill: {name}") for name in evidence.skills]
    return [line for line in lines if line[2].strip()]


def sources_for(text: str, evidence: Evidence, limit: int = 3) -> list[dict]:
    """The profile lines that share most of the statement's wording and named skills."""
    wanted, terms = set(tokens(text)), set(find_terms(text))
    scored = []
    for order, (kind, record, line) in enumerate(supporting_lines(evidence)):
        overlap = len(wanted & set(tokens(line))) + 2 * len(terms & set(find_terms(line)))
        if overlap:
            scored.append((-overlap / (1 + 0.02 * len(line.split())), order, _source(kind, record, line)))
    return [entry for *_, entry in sorted(scored, key=lambda s: s[:2])[:limit]]


def claims(content: ResumeContent, candidate, evidence: Evidence | None = None) -> list[dict]:
    """One entry per material claim: what it says, what type it is, its source and whether it is supported."""
    evidence = evidence or Evidence(candidate)
    out: list[dict] = []

    def add(kind: str, text: str, where: str, source: dict | None, problem: str = ""):
        out.append(
            {
                "type": kind,
                "text": text,
                "where": where,
                "source": source,
                "supported": not problem and source is not None,
                "problem": problem,
            }
        )

    jobs = {(j.title.lower(), j.employer.lower()): j for j in evidence.jobs}
    certificates = [*evidence.certifications, *evidence.unheld_certifications]
    for section in content.sections:
        for item in section.items:
            where = f"{section.title}: {item.title}"
            if section.type == "experience":
                job = jobs.get((item.title.lower(), item.subtitle.lower()))
                source = _source("employment", job, f"{job.title} at {job.employer}") if job else None
                add("job_title", item.title, where, source)
                add("employer", item.subtitle, where, source)
                recorded = job and (month(job.start_date), "Present" if job.is_current else month(job.end_date))
                add(
                    "employment_dates",
                    item.dates,
                    where,
                    source,
                    "" if (item.start, item.end) == recorded else "Dates differ from the profile",
                )
            elif section.type == "education":
                edu = next((e for e in evidence.education if e.degree.lower() == item.title.lower()), None)
                source = _source("education", edu, f"{edu.degree}, {'in progress' if edu.in_progress else 'completed'}") if edu else None
                add("degree", item.title, where, source)
            elif section.type in ("certifications", "custom"):
                cert = next(
                    (c for c in certificates if canonical_of(c.name) == canonical_of(item.title) or c.name.lower() == item.title.lower()),
                    None,
                )
                source = _source("certification", cert, f"{cert.name} ({cert.standing().replace('_', ' ')})") if cert else None
                add("certification", item.title, where, source)
        for keyword in section.keywords:
            name = keyword.removesuffix(" (familiar)")
            found = set(find_terms(name)) | {canonical_of(name)}
            listed = name.lower() in evidence.text.lower() or found & evidence.terms
            add("technical_skill", keyword, section.title, next(iter(sources_for(name, evidence, 1)), None) if listed else None)
        statements = [(section.text, section.title)] if section.text else []
        statements += [(bullet, f"{section.title}: {item.title}") for item in section.items for bullet in item.bullets]
        for text, where in statements:
            problems = statement_problems(text, evidence)
            source = next(iter(sources_for(text, evidence, 1)), None)
            kinds = (
                ("numerical_achievement", NUMBER.search(text)),
                ("management", PEOPLE_MANAGEMENT.search(text)),
                ("security_clearance", CLEARANCE.search(text)),
                ("years_of_experience", DURATION.search(text)),
            )
            material = [kind for kind, match in kinds if match]
            for kind in material or ["statement"]:
                if kind == "years_of_experience" and not problems:
                    source = {
                        "kind": "employment",
                        "id": "",
                        "text": f"Dated employment totals {evidence.years} years, overlaps counted once",
                    }
                add(kind, text, where, source, "; ".join(problems))
    return out
