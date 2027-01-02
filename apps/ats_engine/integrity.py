"""Factual integrity: every claim in a resume must be traceable to a trusted profile fact."""

import re

from apps.candidates.services import total_experience_years, trusted
from apps.resumes.builder import month
from apps.resumes.schema import ResumeContent

from .similarity import tokens
from .taxonomy import canonical_of, find_terms

NUMBER = re.compile(r"\d+(?:[.,]\d+)*%?")
NUMBER_WORDS = {
    w: i
    for i, w in enumerate(
        "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(),
        1,
    )
}
DURATION = re.compile(rf"\b(\d{{1,2}}|{'|'.join(NUMBER_WORDS)})\+?\s+years?\b", re.I)


# Words that turn a duty into a claimed result or a claim of authority.
CLAIMS = re.compile(
    r"\b(reduc|increas|improv|sav|boost|grow|grew|cut|eliminat|achiev|award|success|significant|expert|lead|led|manag|direct|supervis|spearhead)\w*",
    re.I,
)
# Wording that limits the candidate's part. Dropping it turns "helped with" into "did".
PARTIAL = re.compile(r"\b(help|assist|support|contribut|particip|shadow|worked with|worked alongside|part of|involved in|trainee)\w*", re.I)
PROPER = re.compile(r"\b[A-Z][A-Za-z0-9+#.-]*[A-Za-z0-9+#]")


def rewrite_problems(original: str, rewritten: str) -> list[str]:
    """Why a reworded sentence may say more than the sentence it came from. Empty means accept it.

    Deliberately strict: a rejected rewrite only costs wording, an accepted invention costs the candidate.
    """
    problems = []
    if not rewritten.strip():
        return ["empty"]
    old_numbers = {n.replace(",", "") for n in NUMBER.findall(original)}
    new_numbers = {n.replace(",", "") for n in NUMBER.findall(rewritten)}
    if new_numbers - old_numbers:
        problems.append(f"adds figures: {', '.join(sorted(new_numbers - old_numbers))}")
    if old_numbers - new_numbers:
        problems.append("drops a figure")
    if added := set(find_terms(rewritten)) - set(find_terms(original)):
        problems.append(f"adds skills: {', '.join(sorted(added))}")
    known = original.lower()
    names = [w for i, w in enumerate(PROPER.findall(rewritten)) if w.lower() not in known and not (i == 0 and rewritten.startswith(w))]
    if names:
        problems.append(f"adds names: {', '.join(names[:5])}")
    if PARTIAL.search(original) and not PARTIAL.search(rewritten):
        problems.append("drops that the candidate only helped or took part")
    old_stems = set(tokens(original))
    new_claims = [m[0] for m in CLAIMS.finditer(rewritten) if not set(tokens(m[0])) & old_stems]
    if new_claims:
        problems.append(f"adds a claim: {', '.join(new_claims[:5])}")
    added_stems = set(tokens(rewritten)) - old_stems
    if len(added_stems) > max(2, round(0.35 * len(set(tokens(rewritten))))):
        problems.append("introduces too much new wording")
    return problems


# Words that assert a qualification or standing.
CREDENTIALS = re.compile(
    r"\b(certified|certification|licensed|licen[cs]e|registered|chartered|degree|bachelor|master'?s?|mba|phd|doctorate|diploma|fluent)\b",
    re.I,
)


def overclaims(text: str, evidence: "Evidence") -> list[str]:
    """Qualifications, results or authority that no profile line mentions."""
    known = evidence.stems
    found = [m[0] for pattern in (CREDENTIALS, CLAIMS) for m in pattern.finditer(text) if not set(tokens(m[0])) & known]
    return [f"Unsupported claim: {word}" for word in dict.fromkeys(found)]


# Words a resume uses to frame facts. They claim nothing by themselves.
FRAMING = set(
    tokens(
        "experience experienced includes including years year months month professional skilled skills background target role "
        "working work with over more than also both each every about responsible duties career profile strong various"
    )
)
NOVEL_SHARE = 0.45


def unsupported_wording(text: str, evidence: "Evidence") -> list[str]:
    """Sentences made mostly of words that appear nowhere in the profile: a new claim in plain language."""
    known = evidence.stems
    problems = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n", text):
        words = {stem: word for word in re.findall(r"[A-Za-z][A-Za-z+#'-]+", sentence) for stem in tokens(word)}
        claimed = set(words) - FRAMING
        new = claimed - known
        if len(new) >= 2 and len(new) / len(claimed) > NOVEL_SHARE:
            listed = ", ".join(sorted(words[stem] for stem in new)[:6])
            problems.append(f"Unsupported claim: nothing in the profile mentions {listed}")
    return problems


def statement_problems(text: str, evidence: "Evidence", context: str = "") -> list[str]:
    return unsupported_in_text(text, evidence, context) + overclaims(text, evidence) + unsupported_wording(text, evidence)


class Evidence:
    """Snapshot of what may legitimately be claimed for a candidate."""

    def __init__(self, candidate):
        self.jobs = list(trusted(candidate.employment.all()))
        self.education = list(trusted(candidate.education.all()))
        self.certifications = list(trusted(candidate.certifications.all()))
        self.projects = list(trusted(candidate.projects.all()))
        self.skills = [s.name for s in trusted(candidate.skills.all())]
        self.languages = [lang.name for lang in trusted(candidate.languages.all())]
        self.years = total_experience_years(candidate)
        parts = [candidate.summary, candidate.headline, *self.skills, *self.languages]
        for job in self.jobs:
            parts += [job.title, job.employer, *job.bullets]
        for edu in self.education:
            parts += [edu.degree, edu.institution, edu.details]
        for cert in self.certifications:
            parts += [cert.name, cert.issuer]
        for project in self.projects:
            parts += [project.name, *project.bullets]
        self.text = "\n".join(p for p in parts if p)
        self.stems = set(tokens(self.text))
        self.terms = set(find_terms(self.text)) | {canonical_of(s) for s in self.skills}
        self.numbers = {n.replace(",", "") for n in NUMBER.findall(self.text)}

    def terms_detail(self, term: str) -> str:
        for job in self.jobs:
            for bullet in job.bullets:
                if term in find_terms(bullet):
                    return f"{job.title}: {bullet}"
        for cert in self.certifications:
            if term in find_terms(cert.name):
                return f"Certification: {cert.name}"
        return "Listed skill" if term in self.terms else ""


def unsupported_in_text(text: str, evidence: Evidence, context: str = "") -> list[str]:
    problems = []
    for term, surface in find_terms(text).items():
        if term not in evidence.terms:
            problems.append(f"Unsupported skill or qualification: {surface}")
    for match in DURATION.finditer(text):
        years = int(match[1]) if match[1].isdigit() else NUMBER_WORDS[match[1].lower()]
        if years > evidence.years + 0.5 and match[0].lower() not in evidence.text.lower():
            problems.append(f"Unsupported experience duration: {match[0]} (profile shows {evidence.years})")
    for number in NUMBER.findall(text):
        clean = number.replace(",", "")
        if clean not in evidence.numbers and not re.search(rf"{re.escape(number)}\+?\s+years", text, re.I):
            problems.append(f"Unsupported number: {number}" + (f" in {context}" if context else ""))
    return problems


def check(content: ResumeContent, candidate, evidence: Evidence | None = None) -> list[str]:
    evidence = evidence or Evidence(candidate)
    problems: list[str] = []
    if content.header.name.strip().lower() not in (
        candidate.full_name.lower(),
        candidate.preferred_name.lower() or candidate.full_name.lower(),
    ):
        problems.append("Name differs from the profile")
    jobs = {(j.title.lower(), j.employer.lower()): j for j in evidence.jobs}
    for section in content.sections:
        if section.text:
            problems += statement_problems(section.text, evidence, section.title)
        for keyword in section.keywords:
            if section.type == "languages":
                if keyword.split(" (")[0] not in evidence.languages:
                    problems.append(f"Unsupported language: {keyword}")
                continue
            found = find_terms(keyword)
            known = canonical_of(keyword) in evidence.terms or (found and set(found) <= evidence.terms)
            if not known and keyword.lower() not in evidence.text.lower():
                problems.append(f"Unsupported skill or qualification: {keyword}")
        for item in section.items:
            if section.type == "experience":
                job = jobs.get((item.title.lower(), item.subtitle.lower()))
                if job is None:
                    problems.append(f"Employment not in profile: {item.title} at {item.subtitle}")
                elif (item.start, item.end) != (month(job.start_date), "Present" if job.is_current else month(job.end_date)):
                    problems.append(f"Dates changed for {item.title} at {item.subtitle}")
            elif section.type == "education":
                if not any(e.degree.lower() == item.title.lower() for e in evidence.education):
                    problems.append(f"Qualification not in profile: {item.title}")
            elif section.type in ("certifications",) or section.title == "Awards and Honors":
                if not any(
                    canonical_of(c.name) == canonical_of(item.title) or c.name.lower() == item.title.lower()
                    for c in evidence.certifications
                ):
                    problems.append(f"Certification not in profile: {item.title}")
            elif section.type == "projects":
                if not any(p.name.lower() == item.title.lower() for p in evidence.projects):
                    problems.append(f"Project not in profile: {item.title}")
            elif section.type == "custom" and item.title.lower() not in evidence.text.lower():
                problems.append(f"Unverified custom entry: {item.title}")
            for bullet in item.bullets:
                problems += statement_problems(bullet, evidence, item.title)
    return list(dict.fromkeys(problems))
