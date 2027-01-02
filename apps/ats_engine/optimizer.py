"""Bounded, evidence-backed optimisation: each change is kept only if integrity and score hold."""

from apps.ai_engine import gateway
from apps.ai_engine.schemas import RewrittenBullets
from apps.resumes.render import render
from apps.resumes.schema import ResumeContent, Section
from apps.resumes.templates_catalog import clean_settings

from .document_checks import check_rendered
from .integrity import Evidence, check, rewrite_problems
from .scoring import score
from .similarity import cosine
from .taxonomy import ALL_TERMS, canonical_of, find_terms

MAX_ITERATIONS = 3


def highest_degree(evidence: Evidence) -> int | None:
    import re

    from .job_analysis import DEGREE_LEVELS

    levels = [
        level
        for edu in evidence.education
        if not edu.in_progress
        for level, pattern in DEGREE_LEVELS
        if re.search(pattern, edu.degree, re.I)
    ]
    return max(levels, default=None)


def assess(content: ResumeContent, job: dict, candidate, template: str, settings: dict, evidence: Evidence | None = None) -> dict:
    evidence = evidence or Evidence(candidate)
    data = render(content, "pdf", template, clean_settings(settings))
    result = score(content, job, check_rendered(content, data), evidence.years, highest_degree(evidence))
    result["integrity_problems"] = check(content, candidate, evidence)
    result["evidence_integrity"] = max(0, 100 - 20 * len(result["integrity_problems"]))
    return result


def _with_skills(content: ResumeContent, keywords: list[str]) -> ResumeContent:
    out = content.model_copy(deep=True)
    section = out.section("skills")
    if section is None:
        section = Section(type="skills", title="Skills")
        out.sections.insert(1 if out.section("summary") else 0, section)
    section.keywords = keywords
    return out


def _transforms(content: ResumeContent, job: dict, candidate, evidence: Evidence):
    """Yield (description, new_content) proposals in order of expected value."""
    wanted = {r["term"]: r for r in job["requirements"]}
    current = list(content.section("skills").keywords) if content.section("skills") else []  # type: ignore[union-attr]
    have = {canonical_of(k) for k in current}
    additions = [t for t in wanted if t in evidence.terms and t not in have]
    if additions:
        yield f"Added evidenced skills the job asks for: {', '.join(additions)}", _with_skills(content, current + additions)

    spelled = []
    for keyword in current + additions:
        term = canonical_of(keyword)
        aliases = ALL_TERMS.get(term, [])
        acronym = next((a for a in aliases if a.isupper() and len(a) >= 2), "")
        if term in wanted and acronym and acronym not in keyword:
            spelled.append(f"{term} ({acronym})")
        else:
            spelled.append(keyword)
    base = current + additions
    if spelled != base:
        yield "Wrote acronyms together with their full names", _with_skills(content, spelled)

    keywords = list(content.section("skills").keywords) if content.section("skills") else []  # type: ignore[union-attr]
    ordered = sorted(
        keywords,
        key=lambda k: (
            0
            if set(find_terms(k)) & {t for t, r in wanted.items() if r["level"] == "mandatory"}
            else 1
            if set(find_terms(k)) & set(wanted)
            else 2
        ),
    )
    if ordered != keywords:
        yield "Moved the most relevant skills first", _with_skills(content, ordered)

    job_text = " ".join(job.get("responsibilities", []) + [r["evidence"] for r in job["requirements"]])
    reordered = content.model_copy(deep=True)
    changed = False
    for section in reordered.sections:
        for item in section.items:
            ranked = sorted(item.bullets, key=lambda b: -(cosine(b, job_text) + 0.2 * len(set(find_terms(b)) & set(wanted))))
            changed = changed or ranked != item.bullets
            item.bullets = ranked
    if changed:
        yield "Ordered each role's bullets by relevance to the job", reordered

    matched = [t for t in wanted if t in evidence.terms and t not in evidence.exposure][:6]
    if matched and evidence.jobs:
        summary = content.section("summary")
        sentence = f"Experience includes {', '.join(matched)}."
        if summary is None or not set(matched) <= set(find_terms(summary.text)):
            new = content.model_copy(deep=True)
            section = new.section("summary")  # type: ignore[assignment]
            if section is None:
                section = Section(type="summary", title="Professional Summary")
                new.sections.insert(0, section)
            years = int(evidence.years)
            opening = section.text or (
                f"{evidence.jobs[0].title} with {years} years of experience." if years >= 1 else f"{evidence.jobs[0].title}."
            )
            section.text = f"{opening.rstrip()} {sentence}"
            yield "Mentioned job-relevant, evidenced skills in the summary", new

    if job.get("title") and content.header.headline != job["title"]:
        target = content.model_copy(deep=True)
        target.header.headline = f"Target role: {job['title']}"
        if not check(target, candidate, evidence):
            yield "Added a clearly labelled target-role headline", target


def ai_rewrite(content: ResumeContent, candidate) -> tuple[ResumeContent, dict]:
    """Reword experience bullets one role at a time; keep only rewrites that add nothing."""
    new = content.model_copy(deep=True)
    meta: dict = {}
    changed, rejected = 0, []
    for section in new.sections:
        if section.type != "experience":
            continue
        for item in section.items:
            if not item.bullets:
                continue
            result, meta = gateway.complete("rewrite_bullets", {"bullets": item.bullets}, RewrittenBullets, candidate=candidate)
            if len(result.bullets) != len(item.bullets):  # type: ignore[attr-defined]
                rejected.append({"original": item.bullets[0], "reason": ["the model returned a different number of bullets"]})
                continue
            accepted = []
            for original, proposal in zip(item.bullets, result.bullets, strict=True):  # type: ignore[attr-defined]
                if problems := rewrite_problems(original, proposal):
                    rejected.append({"original": original, "proposal": proposal, "reason": problems})
                    accepted.append(original)
                else:
                    changed += proposal != original
                    accepted.append(proposal)
            item.bullets = accepted
    if meta:
        meta = {**meta, "bullets_changed": changed, "bullets_rejected": rejected}
    return new, meta


def optimise(
    content: ResumeContent, job: dict, candidate, template: str, settings: dict, use_ai: bool = True, max_iterations: int = MAX_ITERATIONS
):
    """Return (best_content, report)."""
    evidence = Evidence(candidate)
    baseline = assess(content, job, candidate, template, settings, evidence)
    best, best_result = content, baseline
    applied: list[str] = []
    rejected: list[dict] = []
    ai_meta: dict = {}

    def consider(description: str, proposal: ResumeContent) -> bool:
        nonlocal best, best_result
        new_problems = [p for p in check(proposal, candidate, evidence) if p not in baseline["integrity_problems"]]
        if new_problems:
            rejected.append({"change": description, "reason": new_problems[:5]})
            return False
        result = assess(proposal, job, candidate, template, settings, evidence)
        worse_parsing = result["categories"]["parsing"] < best_result["categories"]["parsing"]
        if (
            result["overall"] < best_result["overall"]
            or worse_parsing
            or len(result["keyword_stuffing"]) > len(best_result["keyword_stuffing"])
        ):
            rejected.append({"change": description, "reason": ["Lowered the score or document integrity"]})
            return False
        if proposal != best:
            best, best_result = proposal, result
            applied.append(description)
            return True
        return False

    for _ in range(max_iterations):
        progressed = False
        for index in range(8):
            proposals = list(_transforms(best, job, candidate, evidence))
            if index >= len(proposals):
                break
            description, proposal = proposals[index]
            if not any(r["change"] == description for r in rejected):
                progressed |= consider(description, proposal)
        if not progressed:
            break
    if use_ai:
        try:
            proposal, ai_meta = ai_rewrite(best, candidate)
            if reasons := [r for item in ai_meta.get("bullets_rejected", []) for r in item["reason"]]:
                rejected.append({"change": "Tightened bullet wording", "reason": list(dict.fromkeys(reasons))[:5]})
            consider("Tightened bullet wording", proposal)
        except gateway.AIError as exc:
            rejected.append({"change": "AI wording pass", "reason": [str(exc)]})

    before = set(baseline["matched_required"] + baseline["matched_preferred"])
    after = set(best_result["matched_required"] + best_result["matched_preferred"])
    missing = best_result["missing_required"] + best_result["missing_preferred"]
    report = {
        "original_score": baseline["overall"],
        "comparison": [
            {"category": name, "before": before_value, "after": best_result["categories"][name]}
            for name, before_value in baseline["categories"].items()
        ],
        "optimised_score": best_result["overall"],
        "improvements": applied,
        "keywords_added": sorted(after - before),
        "keywords_removed": sorted(before - after),
        "missing_qualifications": [t for t in missing if t not in evidence.terms],
        "rejected": rejected,
        "remaining_issues": best_result["issues"],
        "baseline": baseline,
        "result": best_result,
        "ai": ai_meta,
    }
    return best, report
