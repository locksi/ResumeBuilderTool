"""Turn a proposed resume into separate changes that a person accepts or rejects one at a time."""

import difflib

from apps.ats_engine import integrity, provenance
from apps.ats_engine.taxonomy import find_terms

from .schema import ResumeContent, Section


def _requirements(job: dict, before: str, after: str) -> list[str]:
    """Job requirements the new wording brings out."""
    wanted = {r["term"]: r for r in job.get("requirements", [])}
    gained = [t for t in find_terms(after) if t in wanted and t not in find_terms(before)]
    mentioned = gained or [t for t in find_terms(after) if t in wanted]
    return [f"{t} ({wanted[t]['level']})" for t in mentioned[:5]]


def _pairs(old: list[str], new: list[str]) -> list[tuple[str, str]]:
    """Which original bullet each rewritten bullet came from."""
    unused = [b for b in old if b not in new]
    pairs = []
    for bullet in (b for b in new if b not in old):
        best = max(unused, key=lambda o: difflib.SequenceMatcher(None, o, bullet).ratio(), default=None)
        if best is not None:
            unused.remove(best)
            pairs.append((best, bullet))
    return pairs


def diff(base: ResumeContent, proposed: ResumeContent, job: dict, candidate) -> list[dict]:
    """Changes from base to proposed. Each carries its evidence, its reason and the requirement it answers."""
    evidence = integrity.Evidence(candidate)
    out: list[dict] = []

    def add(kind: str, target: dict, before: str, after: str, reason: str):
        problems = integrity.statement_problems(after, evidence) if kind in ("summary", "bullet") else []
        out.append(
            {
                "id": str(len(out)),
                "kind": kind,
                "target": target,
                "before": before,
                "after": after,
                "reason": reason,
                "evidence": provenance.sources_for(after, evidence),
                "requirements": _requirements(job, before, after),
                "problems": problems,
            }
        )

    if base.header.headline != proposed.header.headline:
        add("headline", {}, base.header.headline, proposed.header.headline, "Names the role applied for, labelled as a target")
    originals = {(s.type, s.title): s for s in base.sections}
    for section in proposed.sections:
        key = {"type": section.type, "title": section.title}
        old = originals.get((section.type, section.title))
        if old is None:
            old = Section(type=section.type, title=section.title)
        if old.text != section.text:
            add("summary", key, old.text, section.text, "Brings job-relevant, recorded skills into the summary")
        if old.keywords != section.keywords:
            added = [k for k in section.keywords if k not in old.keywords]
            reason = "Adds recorded skills the job asks for" if added else "Puts the most relevant skills first"
            add("skills", key, ", ".join(old.keywords), ", ".join(section.keywords), reason)
        for index, (before, after) in enumerate(zip(old.items, section.items, strict=False)):
            target = {**key, "item": index, "name": after.title}
            pairs = _pairs(before.bullets, after.bullets)
            for original, rewritten in pairs:
                add("bullet", target, original, rewritten, "Rewords the sentence without adding facts")
            renamed = {new: original for original, new in pairs}
            order = [renamed.get(b, b) for b in after.bullets]
            if order != before.bullets and sorted(order) == sorted(before.bullets):
                add("order", target, "\n".join(before.bullets), "\n".join(order), "Puts the most relevant duties first")
    return out


def apply(base: ResumeContent, changes: list[dict], accepted: set[str]) -> ResumeContent:
    """The base resume with only the accepted changes made."""
    new = base.model_copy(deep=True)
    chosen = [c for c in changes if c["id"] in accepted and not c["problems"]]
    # Reordering is written in terms of the original sentences, so it goes before rewording.
    for change in sorted(chosen, key=lambda c: {"order": 0}.get(c["kind"], 1)):
        target = change["target"]
        if change["kind"] == "headline":
            new.header.headline = change["after"]
            continue
        section = next((s for s in new.sections if (s.type, s.title) == (target["type"], target["title"])), None)
        if section is None:
            section = Section(type=target["type"], title=target["title"])
            new.sections.insert(0 if section.type == "summary" else 1, section)
        if change["kind"] == "summary":
            section.text = change["after"]
        elif change["kind"] == "skills":
            section.keywords = change["after"].split(", ")
        elif change["kind"] == "order":
            section.items[target["item"]].bullets = change["after"].split("\n")
        else:
            bullets = section.items[target["item"]].bullets
            section.items[target["item"]].bullets = [change["after"] if b == change["before"] else b for b in bullets]
    return new
