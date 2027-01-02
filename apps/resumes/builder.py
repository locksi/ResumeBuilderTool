"""Build resume content from the master profile. Only trusted (verified/confirmed) facts are used."""

from apps.candidates.services import trusted

from .schema import Header, Item, ResumeContent, Section
from .templates_catalog import TEMPLATES


def month(value) -> str:
    return value.strftime("%b %Y") if value else ""


def standing_label(certification) -> str:
    """What the date column says, so that a lapsed or unfinished certification never reads as a current one."""
    standing = certification.standing()
    if standing == "in_progress":
        return "In progress"
    if standing == "expired":
        return f"Expired {month(certification.expires)}"
    return month(certification.issued)


def skill_label(skill) -> str:
    return f"{skill.name} (familiar)" if skill.level == "exposure" else skill.name


def profile_header(candidate, headline: str = "") -> Header:
    return Header(
        name=candidate.full_name,
        headline=headline or candidate.headline,
        email=candidate.email,
        phone=candidate.phone,
        location=", ".join(p for p in (candidate.city, candidate.country) if p),
        links=[u for u in (candidate.linkedin_url, candidate.github_url, candidate.portfolio_url) if u],
    )


def from_profile(candidate, template: str = "ats_standard", headline: str = "") -> ResumeContent:
    sections: dict[str, list[Section]] = {}

    def add(section: Section):
        if section.text or section.items or section.keywords:
            sections.setdefault(section.type, []).append(section)

    add(Section(type="summary", title="Professional Summary", text=candidate.summary))
    add(Section(type="skills", title="Skills", keywords=[skill_label(s) for s in trusted(candidate.skills.all())]))
    groups = {"work": "Experience", "military": "Military Service", "volunteer": "Volunteer Experience"}
    jobs = list(trusted(candidate.employment.all()))
    for kind, title in groups.items():
        add(
            Section(
                type="experience",
                title=title,
                items=[
                    Item(
                        title=j.title,
                        subtitle=j.employer,
                        location=j.location,
                        start=month(j.start_date),
                        end="Present" if j.is_current else month(j.end_date),
                        bullets=list(j.bullets),
                    )
                    for j in jobs
                    if j.kind == kind
                ],
            )
        )
    add(
        Section(
            type="projects",
            title="Projects",
            items=[Item(title=p.name, subtitle=p.url, bullets=list(p.bullets)) for p in trusted(candidate.projects.all())],
        )
    )
    add(
        Section(
            type="education",
            title="Education",
            items=[
                Item(
                    title=e.degree,
                    subtitle=e.institution,
                    end=("Expected " if e.in_progress else "") + month(e.end_date)
                    if e.end_date
                    else ("In progress" if e.in_progress else ""),
                    bullets=[e.details] if e.details else [],
                )
                for e in trusted(candidate.education.all())
            ],
        )
    )
    certs = list(trusted(candidate.certifications.all()))
    add(
        Section(
            type="certifications",
            title="Certifications and Training",
            items=[Item(title=c.name, subtitle=c.issuer, end=standing_label(c)) for c in certs if c.kind != "award"],
        )
    )
    add(
        Section(
            type="custom",
            title="Awards and Honors",
            items=[Item(title=c.name, subtitle=c.issuer, end=month(c.issued)) for c in certs if c.kind == "award"],
        )
    )
    add(
        Section(
            type="languages",
            title="Languages",
            keywords=[f"{lang.name} ({lang.level})" if lang.level else lang.name for lang in trusted(candidate.languages.all())],
        )
    )

    order = TEMPLATES[template]["order"]  # type: ignore[index]
    return ResumeContent(header=profile_header(candidate, headline), sections=[s for kind in order for s in sections.get(kind, [])])
