"""Hybrid match score. The thresholds are engineering defaults, not hiring probabilities."""

from apps.ats_engine.integrity import Evidence
from apps.ats_engine.requirements import met
from apps.ats_engine.similarity import cosine, tokens
from apps.candidates.models import CandidatePreference

from . import currency, eligibility
from .models import JobMatch

DEFAULT_WEIGHTS = {"skills": 30, "experience": 25, "education": 15, "location": 15, "preferences": 10, "preferred": 5}
ELIGIBILITY_VALUE = {
    eligibility.ELIGIBLE: 100,
    eligibility.LIKELY: 80,
    eligibility.UNCLEAR: 45,
    eligibility.MANUAL: 40,
    eligibility.INELIGIBLE: 0,
}


def action_for(score: float, status: str) -> str:
    if status == eligibility.INELIGIBLE:
        return "skip"
    if score >= 90:
        return "priority"
    if score >= 80:
        return "auto_candidate" if status == eligibility.ELIGIBLE else "manual_review"
    if score >= 70:
        return "manual_review"
    return "low_priority" if score >= 60 else "skip"


def _share(requirements, evidence):
    stems = set(tokens(evidence.text))
    return 100 * sum(met(r, evidence.terms, stems) for r in requirements) / len(requirements) if requirements else None


def compute(candidate, job, evidence: Evidence | None = None, weights: dict | None = None) -> dict:
    evidence = evidence or Evidence(candidate)
    weights = weights or DEFAULT_WEIGHTS
    preference = getattr(candidate, "preference", None) or CandidatePreference(candidate=candidate)
    analysis = job.analysis
    requirements = analysis.get("requirements", [])
    # Lines with no must/preferred cue still describe the role, so they count towards core skills.
    core = [r for r in requirements if r["level"] in ("mandatory", "unclear")]
    preferred = [r for r in requirements if r["level"] in ("preferred", "desirable")]
    elig = eligibility.assess(candidate, job, evidence)

    duties = analysis.get("responsibilities") or [r["evidence"] for r in requirements]
    bullets = [b for j in evidence.jobs for b in [*j.bullets, j.title]]
    relevance = 100 * sum(min(max(cosine(d, b) for b in bullets) / 0.5, 1) for d in duties) / len(duties) if duties and bullets else None
    title_fit = max((cosine(job.title, t) for t in [*(j.title for j in evidence.jobs), *preference.desired_titles]), default=0)
    experience_parts = [p for p in (relevance, 100 * min(title_fit / 0.7, 1)) if p is not None]
    if analysis.get("min_years"):
        experience_parts.append(min(100.0, 100 * evidence.years / analysis["min_years"]))

    education = [c for c in elig["checks"] if c["check"] in ("education", "certification")]
    education_score = (
        0.0
        if education
        else 100.0
        if analysis.get("degree_level") is not None or any(r["kind"] == "certification" for r in requirements)
        else None
    )

    preference_parts = []
    if job.salary_max and preference.min_salary:
        pay = currency.convert(job.salary_max, job.salary_currency, preference.salary_currency)
        if pay is not None:
            preference_parts.append(100 if pay >= preference.min_salary else 0)
    if preference.employment_types and analysis.get("employment_types"):
        preference_parts.append(100 if set(preference.employment_types) & set(analysis["employment_types"]) else 0)
    if preference.work_modes:
        preference_parts.append(
            100
            if ("remote" if job.is_remote else "onsite") in preference.work_modes
            or (not job.is_remote and "hybrid" in preference.work_modes)
            else 0
        )
    if preference.country_priority and job.country:
        ranking = preference.country_priority
        preference_parts.append(100 - ranking.index(job.country) * 100 // (len(ranking) + 1) if job.country in ranking else 30)

    categories = {
        "skills": _share(core, evidence),
        "experience": sum(experience_parts) / len(experience_parts) if experience_parts else None,
        "education": education_score,
        "location": ELIGIBILITY_VALUE[elig["status"]],
        "preferences": sum(preference_parts) / len(preference_parts) if preference_parts else None,
        "preferred": _share(preferred, evidence),
    }
    applicable = {k: v for k, v in categories.items() if v is not None}
    score = round(sum(v * weights[k] for k, v in applicable.items()) / sum(weights[k] for k in applicable), 1)
    # A posting that names no recognisable skills gives little basis for a high score.
    if categories["skills"] is None:
        score = min(score, 75.0)
    stems = set(tokens(evidence.text))
    held = {r["term"] for r in requirements if met(r, evidence.terms, stems)}
    missing = [r for r in requirements if r["term"] not in held]
    return {
        "score": score,
        "eligibility": elig,
        "action": action_for(score, elig["status"]),
        "categories": {k: (round(v, 1) if v is not None else None) for k, v in categories.items()},
        "missing_requirements": [{"term": r["term"], "level": r["level"]} for r in missing],
        "supporting_evidence": {
            r["term"]: evidence.terms_detail(r["term"]) or "Wording found in the profile" for r in requirements if r["term"] in held
        },
        "explanation": _explain(score, categories, elig, core, evidence),
    }


def _explain(score, categories, elig, core, evidence) -> list[str]:
    lines = [f"Overall match {score}/100; eligibility: {elig['status']}."]
    if core:
        stems = set(tokens(evidence.text))
        have = sum(met(r, evidence.terms, stems) for r in core)
        lines.append(f"{have} of {len(core)} core skills or certifications are evidenced in the profile.")
    else:
        lines.append("The posting names no recognised skills, so the score is capped.")
    lines += [f"{c['check']}: {c['reason']}" for c in elig["checks"] if c["outcome"] != "pass"]
    unused = [k for k, v in categories.items() if v is None]
    if unused:
        lines.append(f"Not assessable and excluded from the score: {', '.join(unused)}.")
    return lines


def match(candidate, job, evidence: Evidence | None = None) -> JobMatch:
    if job.organization_id != candidate.organization_id:
        raise PermissionError("Job belongs to another workspace")
    result = compute(candidate, job, evidence)
    record, _ = JobMatch.objects.update_or_create(
        candidate=candidate,
        job=job,
        defaults={
            "score": result["score"],
            "eligibility": result["eligibility"]["status"],
            "action": result["action"],
            "details": result,
            "profile_version": candidate.profile_version,
            "job_version": job.version,
        },
    )
    return record


def match_all(candidate, limit: int = 500) -> int:
    evidence = Evidence(candidate)
    jobs = candidate.organization.jobs.filter(status="open", excluded=False)[:limit]
    for job in jobs:
        match(candidate, job, evidence)
    return len(jobs)
