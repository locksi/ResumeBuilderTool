"""What an advertisement says about applying by email. Only what is written is returned."""

import re
from urllib.parse import urlparse

from .routes import ADDRESS, APPLY_BY_EMAIL, application_email

ATTACHMENTS = {
    "resume": r"\bresum[eé]s?\b|\bCV\b|curriculum vitae",
    "cover_letter": r"cover(?:ing)? letter|letter of application|application letter",
    "certificates": r"cop(?:y|ies) of (?:your |relevant |academic )?(?:certificates?|qualifications?|diplomas?)|certificates of",
    "transcript": r"\btranscripts?\b",
    "identity": r"\b(?:national )?(?:identification|ID card)\b|\bcopy of (?:your )?passport\b|police record",
    "references": r"(?:names?|letters?) of (?:two|three|\d)? ?(?:professional )?(?:referees|references|recommendation)|reference letters?",
}
LABELS = {
    "resume": "resume",
    "cover_letter": "cover letter",
    "certificates": "copies of certificates",
    "transcript": "transcript",
    "identity": "identification or police record",
    "references": "references",
}
SUBJECT = re.compile(
    r"subject(?:[- ]line)?(?:\s+of\s+(?:the|your)\s+(?:e-?mail|message))?\s*"
    r"(?:(?:should|must)\s+(?:be|read|state|quote|include)|should be marked|:|is|of)\s*"
    r"(?:[\"“']([^\"”'\n]{3,150})[\"”']|([^\n.;]{3,150}))",
    re.I,
)
REFERENCE = re.compile(
    r"\b(?:reference|ref\.?|vacancy|job|circular)\s*(?:no\.?|number|code|#)?\s*[:#]\s*([A-Z0-9][A-Z0-9./_-]{2,30})|"
    r"\b(?:reference|ref\.?|vacancy|job)\s+(?:no\.?|number|code)\s+([A-Z0-9][A-Z0-9./_-]{2,30})",
    re.I,
)
PERSONAL = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com", "aol.com", "icloud.com", "protonmail.com"}
UNMONITORED = re.compile(r"^(no-?reply|do-?not-?reply|mailer-daemon|postmaster)\b", re.I)
PLATFORM_HOSTS = ("linkedin.com", "indeed.com", "remotive.com", "remoteok.com", "weworkremotely.com", "jobbank.gc.ca")


def instructions(job) -> dict | None:
    """Recipient, subject, reference, attachments, formats and deadline; None if the posting does not ask for email."""
    text = job.description
    address = application_email(text)
    if not address or UNMONITORED.match(address):
        return None
    sentences = [m[0] for m in APPLY_BY_EMAIL.finditer(text)]
    around = "\n".join(sentences)
    required = [kind for kind, pattern in ATTACHMENTS.items() if re.search(pattern, around, re.I)] or ["resume"]
    subject = SUBJECT.search(text)
    reference = next((g for m in REFERENCE.finditer(text) for g in m.groups() if g and re.search(r"\d", g)), "")
    formats = []
    if re.search(r"\bPDF\b[^.\n]{0,20}(?:format|only)|(?:in|as) (?:a )?PDF\b", around, re.I):
        formats.append("pdf")
    if re.search(r"\b(?:MS )?Word\b[^.\n]{0,20}(?:format|only|document)|\.docx?\b", around, re.I):
        formats.append("docx")
    return {
        "recipient": address,
        "subject": (subject[1] or subject[2]).strip() if subject else "",
        "reference": reference.rstrip(".-/"),
        "attachments": required,
        "formats": formats,
        "deadline": job.analysis.get("deadline", ""),
        "text": " ".join(" ".join(s.split())[:300] for s in sentences[:3]),
    }


def _squash(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def domain_check(address: str, job) -> tuple[bool, str]:
    """(does the address plausibly belong to the employer, why)."""
    domain = address.rsplit("@", 1)[-1].lower()
    if domain in PERSONAL:
        return False, f"{domain} is a personal mail service, not an employer's domain"
    host = (urlparse(job.url).hostname or "").lower().removeprefix("www.")
    if host and not host.endswith(PLATFORM_HOSTS) and (domain == host or domain.endswith("." + host) or host.endswith("." + domain)):
        return True, f"{domain} matches the site the vacancy was published on"
    if job.origin == "jamaica_osc" and domain.endswith(".gov.jm"):
        return True, f"{domain} is a Government of Jamaica domain"
    name = _squash(re.sub(r"\b(ltd|limited|inc|llc|company|corp|group|the)\b\.?", "", job.company, flags=re.I))
    label = _squash(domain.split(".")[0])
    if len(name) >= 4 and len(label) >= 4 and (name in label or label in name):
        return True, f"{domain} resembles the employer's name"
    return False, f"Nothing shows that {domain} belongs to {job.company or 'the employer'}"


def subject_for(found: dict, job, candidate) -> str:
    subject = found["subject"]
    if subject:
        subject = re.sub(
            r"[\[<{(]\s*(?:your\s+)?(?:full\s+)?name\s*[\]>})]|\byour (?:full )?name\b", candidate.full_name, subject, flags=re.I
        )
        subject = re.sub(r"[\[<{(]\s*(?:job|position|post)(?:\s+title)?\s*[\]>})]", job.title, subject, flags=re.I)
    else:
        reference = f" (ref. {found['reference']})" if found["reference"] else ""
        subject = f"Application: {job.title}{reference} - {candidate.full_name}"
    return " ".join(subject.split())[:200]


__all__ = ["ADDRESS", "LABELS", "domain_check", "instructions", "subject_for"]
