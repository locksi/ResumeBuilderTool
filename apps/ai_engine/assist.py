"""AI drafting helpers used by the interface. Each result is checked against the profile before it is offered."""

from apps.ats_engine.integrity import Evidence, rewrite_problems, unsupported_in_text
from apps.resumes.schema import ResumeContent, Section

from . import gateway
from .schemas import InterviewQuestions, JobSkills, SummaryDraft


def _facts(candidate, evidence: Evidence) -> dict:
    current = evidence.jobs[0].title if evidence.jobs else candidate.headline
    return {
        "current_title": current,
        "years_of_experience": int(evidence.years),
        "skills": evidence.skills[:15],
        "certifications": [c.name for c in evidence.certifications][:6],
        "recent_work": [b for job in evidence.jobs[:2] for b in job.bullets][:6],
    }


def summary_problems(text: str, candidate, evidence: Evidence) -> list[str]:
    facts = _facts(candidate, evidence)
    source = f"{evidence.text}\nCandidate with {facts['years_of_experience']} years of experience. Skills include."
    strict = [p for p in rewrite_problems(source, text) if not p.startswith("drops")]
    # The computed number of years is a fact even though no profile line spells it out.
    strict = [p for p in strict if p != f"adds figures: {facts['years_of_experience']}"]
    return unsupported_in_text(text, evidence) + strict


def draft_summary(content: ResumeContent, candidate) -> tuple[ResumeContent, dict]:
    evidence = Evidence(candidate)
    result, meta = gateway.complete("professional_summary", _facts(candidate, evidence), SummaryDraft, candidate=candidate)
    text = result.summary.strip()  # type: ignore[attr-defined]
    if problems := summary_problems(text, candidate, evidence):
        return content, {**meta, "accepted": False, "proposal": text, "problems": problems[:6]}
    new = content.model_copy(deep=True)
    section = new.section("summary")
    if section is None:
        section = Section(type="summary", title="Professional Summary")
        new.sections.insert(0, section)
    section.text = text
    return new, {**meta, "accepted": True}


def interview_questions(candidate, job) -> dict:
    payload = {
        "job_title": job.title,
        "requirements": [r["term"] for r in job.analysis.get("requirements", [])][:12],
        "responsibilities": job.analysis.get("responsibilities", [])[:8],
    }
    result, meta = gateway.complete("interview_questions", payload, InterviewQuestions, candidate=candidate)
    return {
        "technical": [q[:300] for q in result.technical[:8]],  # type: ignore[attr-defined]
        "behavioural": [q[:300] for q in result.behavioural[:5]],  # type: ignore[attr-defined]
        "meta": meta,
    }


def missed_requirements(job) -> dict:
    """A model's reading of the advertisement, cut down to phrases that are in it and not already listed.

    These are suggestions to read, not requirements: nothing is scored or submitted from them. The payload holds no
    candidate, so the gateway only lets a model running on this server see it.
    """
    payload = {"title": job.title, "advertisement": job.description[:8000]}
    result, meta = gateway.complete("extract_requirements", payload, JobSkills)
    text = job.description.lower()
    listed = [r["term"].lower() for r in job.analysis.get("requirements", [])]
    found: dict[str, str] = {}
    for phrase in result.skills:  # type: ignore[attr-defined]
        phrase = " ".join(phrase.split()).strip(" .,;:")
        key = phrase.lower()
        if 2 <= len(phrase) <= 80 and key in text and not any(key in term or term in key for term in listed):
            found.setdefault(key, phrase)
    return {"phrases": list(found.values())[:15], "meta": meta}
