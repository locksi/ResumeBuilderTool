"""Structured resume content shared by the editor, renderers, ATS engine and integrity checker."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Header(_Strict):
    name: str
    headline: str = ""  # target role, clearly separate from employment history
    email: str = ""
    phone: str = ""
    location: str = ""
    links: list[str] = Field(default_factory=list)


class Item(_Strict):
    title: str = ""
    subtitle: str = ""  # employer / institution / issuer
    location: str = ""
    start: str = ""  # display strings, e.g. "Jan 2020"
    end: str = ""
    bullets: list[str] = Field(default_factory=list)

    @property
    def dates(self) -> str:
        return " – ".join(p for p in (self.start, self.end) if p)


SectionType = Literal["summary", "skills", "experience", "education", "certifications", "projects", "languages", "custom"]


class Section(_Strict):
    type: SectionType
    title: str
    text: str = ""
    items: list[Item] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)  # skills and languages


class ResumeContent(_Strict):
    header: Header
    sections: list[Section] = Field(default_factory=list)

    def section(self, kind: str) -> Section | None:
        return next((s for s in self.sections if s.type == kind), None)

    def plain_text(self) -> str:
        h = self.header
        lines = [h.name, h.headline, " | ".join(p for p in (h.email, h.phone, h.location) if p), " | ".join(h.links)]
        for section in self.sections:
            lines += ["", section.title.upper()]
            if section.text:
                lines.append(section.text)
            if section.keywords:
                lines.append(", ".join(section.keywords))
            for item in section.items:
                lines.append(" — ".join(p for p in (item.title, item.subtitle) if p))
                meta = " | ".join(p for p in (item.dates, item.location) if p)
                if meta:
                    lines.append(meta)
                lines += [f"• {b}" for b in item.bullets]
        return "\n".join(line for i, line in enumerate(lines) if line or (i and lines[i - 1])).strip() + "\n"
