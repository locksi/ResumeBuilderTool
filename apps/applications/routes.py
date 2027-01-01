"""How an application can reach an employer, and why nothing more automatic is used.

Greenhouse, Lever and Ashby accept applications by API only with the employer's own key, which a candidate does not
hold. The job feeds and government listings offer no submission API. Those are therefore completed by the person.
"""

import re
from dataclasses import dataclass
from email.message import EmailMessage
from urllib.parse import urlparse

from .automation import host_allowed

EMPLOYER_KEY = "Its submission API needs the employer's own API key, which applicants are not given."
NO_API = "It offers applicants no submission interface."
PLATFORMS = {
    "greenhouse.io": ("Greenhouse", EMPLOYER_KEY),
    "lever.co": ("Lever", EMPLOYER_KEY),
    "ashbyhq.com": ("Ashby", EMPLOYER_KEY),
    "jobbank.gc.ca": ("Job Bank", "Apply the way the posting's 'How to apply' section says."),
    "remotive.com": ("Remotive", NO_API),
    "remoteok.com": ("Remote OK", NO_API),
    "weworkremotely.com": ("We Work Remotely", NO_API),
    "osc.gov.jm": ("Office of the Services Commissions", "Circulars are answered by email or post."),
    "linkedin.com": ("LinkedIn", "Its terms forbid automated applying."),
    "indeed.com": ("Indeed", "Its terms forbid automated applying."),
}
ADDRESS = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
APPLY_BY_EMAIL = re.compile(
    r"(?:applications?[^.]{0,80}(?:submitted|sent|addressed|forwarded)|(?:send|email|e-mail|forward|submit)\s+(?:us\s+)?"
    r"(?:your\s+|an?\s+)?(?:application|resume|résumé|cv)|apply by e-?mail)(?P<rest>.{0,600})",
    re.I | re.S,
)


@dataclass(frozen=True)
class Route:
    method: str  # automated_form / email / website
    platform: str
    url: str
    email: str = ""
    why: str = ""


def application_email(description: str) -> str:
    """The address a posting asks applications to be sent to; other addresses (contact, webmaster) are ignored."""
    for match in APPLY_BY_EMAIL.finditer(description):
        if address := ADDRESS.search(match["rest"]):
            return address[0].rstrip(".")
    return ""


def route_for(job) -> Route:
    url = job.apply_url or job.url
    host = (urlparse(url).hostname or "").lower()
    platform, why = next((v for k, v in PLATFORMS.items() if host == k or host.endswith("." + k)), ("Employer website", ""))
    if url and host_allowed(url):
        return Route("automated_form", "Authorised test or employer form", url)
    if address := application_email(job.description):
        return Route("email", platform, url, address, why or "The posting asks for applications by email.")
    return Route("website", platform, url, why=why or "This site has not been authorised for automated submission.")


def email_draft(application, address: str) -> bytes:
    """An unsent .eml with the documents attached, for the person to review and send from their own mail account."""
    from apps.core.storage import read_private

    candidate, job = application.candidate, application.job
    message = EmailMessage()
    message["To"] = address
    message["From"] = candidate.email
    message["Subject"] = f"Application: {job.title} — {candidate.full_name}".replace("\n", " ")
    message["X-Unsent"] = "1"
    message.set_content(application.cover_letter.text if application.cover_letter else "Please find my resume attached.")
    for document in application.documents.all():
        message.add_attachment(read_private(document.path), maintype="application", subtype="pdf", filename=document.filename)
    return message.as_bytes()
