"""Discovery adapters for documented public job board APIs. Discovery only: none of these submit."""

import datetime as dt
import html
from dataclasses import dataclass
from urllib.parse import quote

from bs4 import BeautifulSoup

from apps.core.net import safe_get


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


def _iso(value) -> dt.datetime | None:
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.UTC)
    except (ValueError, TypeError):
        return None


def parse_greenhouse(data: dict, company: str) -> list[RawJob]:
    jobs = []
    for item in data["jobs"]:
        location = (item.get("location") or {}).get("name", "")
        jobs.append(
            RawJob(
                external_id=str(item["id"]),
                title=item["title"],
                company=company or item.get("company_name", ""),
                location=location,
                description=html_to_text(html.unescape(item.get("content", ""))),
                url=item["absolute_url"],
                apply_url=item["absolute_url"],
                is_remote="remote" in location.lower(),
                posted_at=_iso(item.get("first_published") or item.get("updated_at")),
            )
        )
    return jobs


def parse_lever(data: list, company: str) -> list[RawJob]:
    jobs = []
    for item in data:
        categories = item.get("categories") or {}
        parts = [item.get("descriptionPlain", "")]
        for block in item.get("lists", []):
            parts += [block.get("text", ""), html_to_text(block.get("content", ""))]
        parts.append(item.get("additionalPlain", ""))
        location = categories.get("location", "")
        jobs.append(
            RawJob(
                external_id=item["id"],
                title=item["text"],
                company=company,
                location=location,
                description="\n".join(p for p in parts if p),
                url=item.get("hostedUrl", ""),
                apply_url=item.get("applyUrl", ""),
                is_remote=item.get("workplaceType") == "remote" or "remote" in location.lower(),
                country=(item.get("country") or "")[:2],
                posted_at=dt.datetime.fromtimestamp(item["createdAt"] / 1000, dt.UTC) if item.get("createdAt") else None,
            )
        )
    return jobs


def parse_ashby(data: dict, company: str) -> list[RawJob]:
    jobs = []
    for item in data["jobs"]:
        if item.get("isListed") is False:
            continue
        location = item.get("location", "")
        jobs.append(
            RawJob(
                external_id=item["id"],
                title=item["title"],
                company=company,
                location=location,
                description=item.get("descriptionPlain") or html_to_text(item.get("descriptionHtml", "")),
                url=item.get("jobUrl", ""),
                apply_url=item.get("applyUrl", ""),
                is_remote=bool(item.get("isRemote")) or "remote" in location.lower(),
                posted_at=_iso(item.get("publishedAt")),
            )
        )
    return jobs


def parse_remotive(data: dict, company: str) -> list[RawJob]:
    jobs = []
    for item in data["jobs"]:
        required = item.get("candidate_required_location", "")
        description = html_to_text(item.get("description", ""))
        if item.get("salary"):
            description += f"\nSalary: {item['salary']}"
        jobs.append(
            RawJob(
                external_id=str(item["id"]),
                title=item["title"],
                company=item.get("company_name", ""),
                location=f"Remote - {required}" if required else "Remote",
                description=description,
                url=item["url"],
                apply_url=item["url"],
                is_remote=True,
                posted_at=_iso(item.get("publication_date")),
            )
        )
    return jobs


ADAPTERS = {
    "greenhouse": ("https://boards-api.greenhouse.io/v1/boards/{id}/jobs?content=true", parse_greenhouse),
    "lever": ("https://api.lever.co/v0/postings/{id}?mode=json", parse_lever),
    "ashby": ("https://api.ashbyhq.com/posting-api/job-board/{id}", parse_ashby),
    "remotive": ("https://remotive.com/api/remote-jobs?search={id}&limit=100", parse_remotive),
}


def fetch(kind: str, identifier: str, company: str = "") -> list[RawJob]:
    url_template, parser = ADAPTERS[kind]
    try:
        response = safe_get(url_template.format(id=quote(identifier, safe="")), max_bytes=30 * 1024 * 1024, timeout=40)
        if response.status_code != 200:
            raise SourceError(f"{kind} returned HTTP {response.status_code}")
        return parser(response.json(), company or (identifier if kind != "remotive" else ""))  # type: ignore[operator]
    except SourceError:
        raise
    except Exception as exc:
        raise SourceError(f"{kind} fetch failed: {type(exc).__name__}: {exc}") from exc


def fetch_url(url: str) -> RawJob:
    """Import one user-supplied vacancy page. JSON-LD JobPosting is preferred when present."""
    import json

    response = safe_get(url)
    if response.status_code != 200:
        raise SourceError(f"The page returned HTTP {response.status_code}")
    soup = BeautifulSoup(response.text, "html.parser")
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except ValueError:
            continue
        for item in data if isinstance(data, list) else data.get("@graph", [data]):
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                organisation = item.get("hiringOrganization") or {}
                address = (
                    (item.get("jobLocation") or [{}])[0] if isinstance(item.get("jobLocation"), list) else item.get("jobLocation") or {}
                ).get("address") or {}
                return RawJob(
                    external_id="",
                    title=item.get("title", ""),
                    url=url,
                    apply_url=url,
                    company=organisation.get("name", "") if isinstance(organisation, dict) else str(organisation),
                    location=", ".join(
                        str(address.get(k)) for k in ("addressLocality", "addressRegion", "addressCountry") if address.get(k)
                    ),
                    description=html_to_text(html.unescape(item.get("description", ""))),
                    is_remote=item.get("jobLocationType") == "TELECOMMUTE",
                    posted_at=_iso(item.get("datePosted")),
                )
    for tag in soup(["script", "style", "nav", "header", "footer", "form"]):
        tag.decompose()
    title = soup.find("h1") or soup.title
    body = html_to_text(str(soup.find("main") or soup.body or soup))
    if len(body) < 200:
        raise SourceError("Could not extract a job description; paste it instead")
    return RawJob(
        external_id="",
        title=title.get_text(strip=True) if title else "Untitled vacancy",
        company="",
        location="",
        description=body[:20000],
        url=url,
        apply_url=url,
    )
