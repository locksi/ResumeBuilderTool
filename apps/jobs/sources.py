"""Discovery adapters for public job board APIs and feeds. Discovery only: none of these submit."""

import datetime as dt
import html
import re
from urllib.parse import quote

from bs4 import BeautifulSoup

from apps.core.net import safe_get

from . import feeds
from .raw import RawJob, SourceError, html_to_text, job_posting
from .raw import iso_datetime as _iso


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


# A listing that is complete: a vacancy that is no longer in it has closed.
COMPLETE = {"greenhouse", "lever", "ashby", "smartrecruiters", "recruitee", "jamaica_osc", "careers"}
# The shortest polite interval between reads of each source, in hours.
MIN_INTERVAL = {"remotive": 6, "remoteok": 1, "weworkremotely": 1, "jobbank": 6, "jamaica_osc": 12, "careers": 12}
ATTRIBUTION = {"remotive": "Remotive", "remoteok": "Remote OK", "weworkremotely": "We Work Remotely", "jobbank": "Job Bank"}
WWR = "https://weworkremotely.com"


def fetch(kind: str, identifier: str, company: str = "", known: set[str] | None = None) -> list[RawJob]:
    known = known or set()
    try:
        if kind in ADAPTERS:
            url_template, parser = ADAPTERS[kind]
            response = feeds._get(url_template.format(id=quote(identifier, safe="")), max_bytes=30 * 1024 * 1024, timeout=40)
            return parser(response.json(), company or (identifier if kind != "remotive" else ""))  # type: ignore[operator]
        term = "" if identifier.lower() == "all" else identifier.lower()
        if kind == "smartrecruiters":
            return feeds.smartrecruiters(identifier, company, known)
        if kind == "recruitee":
            if not re.fullmatch(r"[a-z0-9-]{1,60}", identifier.lower()):
                raise SourceError("A Recruitee identifier is the subdomain, for example 'acme' for acme.recruitee.com")
            url = f"https://{identifier.lower()}.recruitee.com/api/offers/"
            return feeds.parse_recruitee(feeds._get(url, max_bytes=30 * 1024 * 1024, timeout=40).json(), company)
        if kind == "remoteok":
            return feeds.parse_remoteok(feeds._get("https://remoteok.com/api", timeout=40).json(), term)
        if kind == "weworkremotely":
            url = f"{WWR}/categories/{quote(term, safe='')}.rss" if term else f"{WWR}/remote-jobs.rss"
            return feeds.parse_weworkremotely(feeds._get(url, timeout=40).content)
        if kind == "jobbank":
            return feeds.jobbank(identifier, known)
        if kind == "jamaica_osc":
            return feeds.jamaica_osc(known)
        if kind == "rss":
            return feeds.parse_feed(feeds._get(identifier).content, company)
        if kind == "careers":
            return feeds.careers(identifier, company, known)
        raise SourceError(f"Unknown source kind: {kind}")
    except SourceError:
        raise
    except Exception as exc:
        raise SourceError(f"{kind} fetch failed: {type(exc).__name__}: {exc}") from exc


def fetch_url(url: str) -> RawJob:
    """Import one user-supplied vacancy page. JSON-LD JobPosting is preferred when present."""
    response = safe_get(url)
    if response.status_code != 200:
        raise SourceError(f"The page returned HTTP {response.status_code}")
    if posting := job_posting(response.text, url):
        return posting
    soup = BeautifulSoup(response.text, "html.parser")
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
