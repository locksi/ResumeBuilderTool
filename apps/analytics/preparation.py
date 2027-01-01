"""Skill gap analysis and interview preparation, derived from job text and profile facts."""

from collections import Counter

from apps.ats_engine.integrity import Evidence
from apps.ats_engine.requirements import met
from apps.ats_engine.similarity import cosine, tokens
from apps.ats_engine.taxonomy import CERTIFICATIONS


def skill_gaps(candidate) -> list[dict]:
    """Requirements seen in this candidate's matched jobs that the profile does not evidence."""
    evidence = Evidence(candidate)
    matches = candidate.matches.select_related("job")
    stems = set(tokens(evidence.text))
    total, mandatory = Counter(), Counter()
    for match in matches:
        for requirement in match.job.analysis.get("requirements", []):
            if not met(requirement, evidence.terms, stems):
                total[requirement["term"]] += 1
                mandatory[requirement["term"]] += requirement["level"] == "mandatory"
    count = len(matches) or 1
    return [
        {
            "term": term,
            "jobs": n,
            "share": round(100 * n / count),
            "mandatory_in": mandatory[term],
            "kind": "certification" if term in CERTIFICATIONS else "skill",
            # Rough planning heuristic, not a measured estimate.
            "effort": "high (formal certification)" if term in CERTIFICATIONS else "unknown: depends on your background",
        }
        for term, n in sorted(total.items(), key=lambda kv: (-mandatory[kv[0]], -kv[1]))[:20]
    ]


def interview_pack(candidate, job) -> dict:
    evidence = Evidence(candidate)
    requirements = job.analysis.get("requirements", [])
    bullets = [(b, j) for j in evidence.jobs for b in j.bullets]
    answers = []
    for duty in job.analysis.get("responsibilities", [])[:6]:
        if not bullets:
            break
        bullet, role = max(bullets, key=lambda pair: cosine(duty, pair[0]))
        if cosine(duty, bullet) == 0:
            continue
        answers.append(
            {
                "question": f"Tell me about a time you did this: {duty}",
                "situation": f"Your time as {role.title} at {role.employer}.",
                "task": "Describe what you were asked to achieve.",
                "action": bullet,
                "result": "State the real outcome. Add figures only if you can support them.",
            }
        )
    return {
        "technical": [
            f"How have you used {r['term']}? Describe a problem you solved with it." for r in requirements if r["term"] in evidence.terms
        ][:8],
        "behavioural": [
            "Tell me about a time you handled competing priorities.",
            "Describe a mistake you made and what you changed afterwards.",
            "Tell me about a disagreement with a colleague and how it was resolved.",
        ],
        "scenarios": [f"How would you approach this in your first month: {d}" for d in job.analysis.get("responsibilities", [])[:3]],
        "star_outlines": answers,
        "research": [
            f"What {job.company or 'the employer'} does and who its customers are",
            "Recent announcements from the employer's own site",
            "The team this role sits in",
            "Why the role is open",
        ],
        "ask_interviewer": [
            "What would success look like after six months?",
            "What is the hardest part of this role today?",
            "How is the team organised?",
        ],
        "gaps": [r["term"] for r in requirements if r["term"] not in evidence.terms],
    }
