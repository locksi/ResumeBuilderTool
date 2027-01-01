"""Cover letters assembled from verified facts; an AI polish is accepted only if it adds nothing."""

import io

from django.utils.html import escape
from docx import Document as Docx

from apps.ai_engine import gateway
from apps.ai_engine.schemas import CoverLetterDraft
from apps.ats_engine.integrity import PARTIAL, Evidence, rewrite_problems, unsupported_in_text
from apps.ats_engine.similarity import cosine
from apps.ats_engine.taxonomy import find_terms
from apps.resumes.render import html_to_pdf

from .models import CoverLetter

STYLES = {
    "formal": (
        "Dear Hiring Manager,",
        "I am writing to apply for the {role} position{at}.",
        "Thank you for your consideration. I would welcome the opportunity to discuss my application.",
        "Yours faithfully,",
    ),
    "concise": ("Hello,", "Please consider me for the {role} role{at}.", "I would be glad to talk further.", "Regards,"),
    "executive": (
        "Dear Hiring Manager,",
        "I wish to be considered for the {role} appointment{at}.",
        "I would value a conversation about your priorities for this role.",
        "Sincerely,",
    ),
    "technical": (
        "Dear Hiring Team,",
        "I am applying for the {role} position{at}.",
        "I would be happy to walk through the work described above in a technical conversation.",
        "Regards,",
    ),
    "entry_level": (
        "Dear Hiring Manager,",
        "I am writing to apply for the {role} position{at}.",
        "I am keen to learn and would welcome the chance to meet with you.",
        "Yours sincerely,",
    ),
    "career_transition": (
        "Dear Hiring Manager,",
        "I am applying for the {role} position{at} as I move into the next stage of my career.",
        "I would welcome the opportunity to explain how my experience carries across.",
        "Sincerely,",
    ),
}


def draft(candidate, job, style: str = "formal", motivation: str = "", evidence: Evidence | None = None) -> list[str]:
    evidence = evidence or Evidence(candidate)
    greeting, opening, closing, signoff = STYLES.get(style, STYLES["formal"])
    paragraphs = [greeting, opening.format(role=job.title, at=f" at {job.company}" if job.company else "")]
    wanted = {r["term"] for r in job.analysis.get("requirements", [])}
    matched = [t for t in (r["term"] for r in job.analysis.get("requirements", [])) if t in evidence.terms][:6]
    if evidence.jobs:
        current = evidence.jobs[0]
        verb = "I currently work" if current.is_current else "Most recently I worked"
        sentence = f"{verb} as {current.title}" + (f" at {current.employer}" if current.employer else "") + "."
        if matched:
            sentence += f" My background includes {', '.join(matched)}, which your advertisement asks for."
        paragraphs.append(sentence)
    elif matched:
        paragraphs.append(f"My background includes {', '.join(matched)}.")
    bullets = [b for j in evidence.jobs for b in j.bullets] + [b for p in evidence.projects for b in p.bullets]
    relevant = sorted(bullets, key=lambda b: -(len(set(find_terms(b)) & wanted) + cosine(b, job.description)))[:3]
    if relevant:
        paragraphs.append("Relevant work I have done:\n" + "\n".join(f"• {b}" for b in relevant))
    certifications = [c.name for c in evidence.certifications if set(find_terms(c.name)) & wanted]
    if certifications:
        paragraphs.append(f"I hold: {', '.join(certifications)}.")
    if motivation.strip():
        paragraphs.append(motivation.strip())
    name = candidate.full_name
    contact = " | ".join(p for p in (candidate.email, candidate.phone) if p)
    paragraphs += [closing, f"{signoff}\n{name}" + (f"\n{contact}" if contact else "")]
    return paragraphs


def create(candidate, job, style: str = "formal", motivation: str = "", use_ai: bool = False) -> CoverLetter:
    evidence = Evidence(candidate)
    paragraphs = draft(candidate, job, style, motivation, evidence)
    meta: dict = {"source": "template", "style": style}
    if use_ai:
        payload = {"draft_paragraphs": paragraphs, "evidence": evidence.text[:6000], "job_title": job.title}
        try:
            result, info = gateway.complete("cover_letter", payload, CoverLetterDraft, candidate=candidate)
            written, original = "\n".join(result.paragraphs), "\n".join(paragraphs)
            problems = check_text(written, original, candidate, job, evidence)
            source = f"{original}\n{evidence.text}\n{job.title}\n{job.company}"
            problems += [p for p in rewrite_problems(source, written) if not p.startswith("drops")]
            if len(PARTIAL.findall(written)) < len(PARTIAL.findall(original)):
                problems.append("drops that the candidate only helped or took part")
            if problems:
                meta["ai_rejected"] = problems[:5]
            else:
                paragraphs, meta = result.paragraphs, {**meta, **info, "source": "ai_polished"}
        except gateway.AIError as exc:
            meta["ai_error"] = str(exc)
    last = CoverLetter.objects.filter(candidate=candidate, job=job).first()
    return CoverLetter.objects.create(
        candidate=candidate, job=job, style=style, text="\n\n".join(paragraphs), meta=meta, number=(last.number + 1) if last else 1
    )


def check_text(text: str, source: str, candidate, job, evidence: Evidence) -> list[str]:
    """Anything already in the template draft (job title, company, motivation) is allowed."""
    allowed = set(unsupported_in_text(source, evidence))
    return [p for p in unsupported_in_text(text, evidence) if p not in allowed]


def render(letter: CoverLetter, fmt: str) -> bytes:
    if fmt == "txt":
        return letter.text.encode()
    if fmt == "docx":
        document = Docx()
        for paragraph in letter.text.split("\n\n"):
            document.add_paragraph(paragraph)
        document.core_properties.author = letter.candidate.full_name
        buffer = io.BytesIO()
        document.save(buffer)
        return buffer.getvalue()
    if fmt == "pdf":
        body = "".join(f"<p>{escape(p).replace(chr(10), '<br>')}</p>" for p in letter.text.split("\n\n"))
        return html_to_pdf(
            f"<html><head><style>@page{{margin:25mm}}body{{font-family:'Liberation Sans';font-size:11pt;line-height:1.35}}</style></head><body>{body}</body></html>"
        )
    raise ValueError(fmt)
