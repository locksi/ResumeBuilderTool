"""The shape every discovery adapter returns, and the helpers they share."""

import datetime as dt
import html
import json
from dataclasses import dataclass

from bs4 import BeautifulSoup

from apps.ats_engine.job_analysis import COUNTRY_NAMES


class SourceError(RuntimeError):
    pass


@dataclass
class RawJob:
    external_id: str
    title: str
    company: str
    location: str
    description: str
    url: str
    apply_url: str = ""
    is_remote: bool = False
    country: str = ""
    posted_at: dt.datetime | None = None
    expires_at: dt.datetime | None = None
    salary: dict | None = None  # only when the source states it as structured data


def html_to_text(value: str) -> str:
    soup = BeautifulSoup(value or "", "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    for li in soup.find_all("li"):
        li.insert(0, "• ")
    for tag in soup.find_all(["p", "li", "br", "div", "h1", "h2", "h3", "h4", "ul"]):
        tag.append("\n")
    lines = [" ".join(line.split()) for line in soup.get_text().splitlines()]
    return "\n".join(line for line in lines if line and line != "•")


def iso_datetime(value) -> dt.datetime | None:
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.UTC)
    except (ValueError, TypeError):
        return None


def country_name(code: str) -> str:
    """schema.org often gives ISO codes ("JM"); spell out the ones location matching knows."""
    return next((name.title() for name, known in COUNTRY_NAMES.items() if known == str(code).strip().upper() and len(name) > 3), code)


def job_posting(page: str, url: str) -> RawJob | None:
    """The first schema.org JobPosting in a page's structured data."""
    for script in BeautifulSoup(page, "html.parser").find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except ValueError:
            continue
        for item in data if isinstance(data, list) else data.get("@graph", [data]):
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                organisation = item.get("hiringOrganization") or {}
                location = item.get("jobLocation") or {}
                if isinstance(location, list):
                    location = location[0] if location else {}
                address = location.get("address") or {}
                country = address.get("addressCountry")
                country = country.get("name") if isinstance(country, dict) else country
                country = country_name(country) if country and len(str(country).strip()) == 2 else country
                return RawJob(
                    external_id="",
                    title=item.get("title", ""),
                    url=url,
                    apply_url=url,
                    company=organisation.get("name", "") if isinstance(organisation, dict) else str(organisation),
                    location=", ".join(str(v) for v in (address.get("addressLocality"), address.get("addressRegion"), country) if v),
                    description=html_to_text(html.unescape(item.get("description", ""))),
                    is_remote=item.get("jobLocationType") == "TELECOMMUTE",
                    posted_at=iso_datetime(item.get("datePosted")),
                    expires_at=iso_datetime(item.get("validThrough")),
                )
    return None
