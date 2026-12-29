"""Scam and suspicious-vacancy indicators. These are warnings, not findings of fraud."""

import re
from urllib.parse import urlparse

HIGH = [
    (
        r"(pay|send|deposit|transfer)[^.\n]{0,40}(registration|processing|application|training|placement) fee|(registration|processing|application|placement) fee (is )?(required|of)",
        "Asks for an upfront fee",
    ),
    (r"(bank account|credit card|debit card|online banking)[^.\n]{0,40}(details|number|password|login|pin)", "Asks for banking details"),
    (r"(western union|moneygram|gift cards?|bitcoin|crypto(currency)? (wallet|payment))", "Mentions untraceable payment methods"),
    (r"(receive|forward|reship)[^.\n]{0,30}(packages|parcels|funds on our behalf)", "Looks like a reshipping or money-mule role"),
]
MEDIUM = [
    (r"(social security|national insurance|passport|trn) number", "Asks for identity numbers in the advert"),
    (r"[\w.+-]+@(gmail|yahoo|hotmail|outlook|protonmail)\.com", "Contact uses a free email address"),
    (r"(contact|message|interview)[^.\n]{0,30}(whatsapp|telegram)", "Recruitment over a messaging app"),
    (r"no experience (needed|required)[^.\n]{0,80}(\$|usd)\s?\d{1,3},?\d{3}\s*(per|a)\s*week", "Unrealistic compensation"),
    (r"(earn|make) (up to )?\$?\d{3,}[^.\n]{0,20}(per|a) (day|hour)", "Unrealistic compensation"),
]
SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd"}
BLOCKED_DOMAINS: set[str] = set()


def assess(title: str, company: str, description: str, apply_url: str) -> tuple[str, list[str]]:
    text = f"{title}\n{description}"
    high = [reason for pattern, reason in HIGH if re.search(pattern, text, re.I)]
    medium = [reason for pattern, reason in MEDIUM if re.search(pattern, text, re.I)]
    host = (urlparse(apply_url).hostname or "").lower()
    if host in BLOCKED_DOMAINS:
        return "BLOCKED", ["Application domain is on the block list"]
    if host in SHORTENERS:
        medium.append("Application link uses a URL shortener")
    if apply_url.startswith("http://") and host not in ("localhost", "127.0.0.1"):
        medium.append("Application link is not HTTPS")
    if not company.strip():
        medium.append("Employer is not identified")
    reasons = list(dict.fromkeys(high + medium))
    if high or len(medium) >= 3:
        return "HIGH_RISK", reasons
    return ("REVIEW_RECOMMENDED", reasons) if medium else ("LOW_RISK", [])
