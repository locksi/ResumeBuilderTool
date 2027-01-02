"""Feed and public-page discovery: Remote OK, We Work Remotely, Job Bank, Jamaican government and employer sites.

Only pages and feeds that need no sign-in are read, robots.txt is honoured for page fetches, and detail pages are
fetched slowly and in small batches. Everything returned is untrusted text.
"""

import json
import re
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urljoin, urlparse
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup

from apps.core.net import USER_AGENT, safe_get

from .raw import RawJob, SourceError, html_to_text, iso_datetime, job_posting

DETAIL_LIMIT = 15
ATOM = "{http://www.w3.org/2005/Atom}"


def _get(url: str, **kwargs):
    response = safe_get(url, **kwargs)
    if response.status_code != 200:
        raise SourceError(f"{urlparse(url).netloc} returned HTTP {response.status_code}")
    return response


def _xml(content: bytes) -> ET.Element:
    if b"<!DOCTYPE" in content[:2000] or b"<!ENTITY" in content:
        raise SourceError("Feed declares a document type or entities and was not parsed")
    return ET.fromstring(content)  # noqa: S314 - DTDs and entities are rejected above


def robots(url: str) -> tuple[bool, float]:
    """(may fetch, seconds to wait between requests). A missing robots.txt permits; an unreadable one does not."""
    parts = urlparse(url)
    response = safe_get(f"{parts.scheme}://{parts.netloc}/robots.txt", max_bytes=500_000)
    if response.status_code >= 500:
        return False, 0
    parser = RobotFileParser()
    parser.parse(response.text.splitlines() if response.status_code == 200 else [])
    delay = parser.crawl_delay(USER_AGENT)
    return parser.can_fetch(USER_AGENT, url), min(float(delay or 1), 10)


def _details(stubs: list[RawJob], known: set[str], read) -> list[RawJob]:
    """Read the page behind each new stub. Known ones are returned bare, which marks them as still listed."""
    result, fetched, delay = [], 0, None
    for stub in stubs:
        if stub.external_id in known:
            result.append(stub)
            continue
        if fetched >= DETAIL_LIMIT:
            continue
        allowed, wait = robots(stub.url)
        if not allowed:
            continue
        if delay is not None:
            time.sleep(delay)
        delay, fetched = wait, fetched + 1
        try:
            if job := read(stub):
                result.append(job)
        except Exception:  # noqa: BLE001, S112 - one unreadable vacancy must not lose the rest
            continue
    return result


def _fix_encoding(text: str) -> str:
    if "â\x80" not in text and "Ã" not in text:
        return text
    try:
        return text.encode("latin-1").decode("utf-8")
    except UnicodeError:
        return text


def parse_remoteok(data: list, tag: str) -> list[RawJob]:
    jobs = []
    for item in data:
        if "position" not in item or (tag and tag not in [str(t).lower() for t in item.get("tags", [])]):
            continue
        description = html_to_text(_fix_encoding(item.get("description", "")))
        description = "\n".join(line for line in description.splitlines() if not line.startswith("Please mention the word"))
        low, high = int(item.get("salary_min") or 0), int(item.get("salary_max") or 0)
        jobs.append(
            RawJob(
                external_id=str(item["id"]),
                title=_fix_encoding(item["position"]),
                company=_fix_encoding(item.get("company", "")),
                location=f"Remote - {item['location']}" if item.get("location") else "Remote",
                description=description,
                url=item["url"],
                apply_url=item.get("apply_url") or item["url"],
                is_remote=True,
                posted_at=iso_datetime(item.get("date")),
                salary={"min": low, "max": high or low, "currency": "USD", "period": "year", "evidence": "Remote OK listing"}
                if low
                else None,
            )
        )
    return jobs


def parse_weworkremotely(content: bytes) -> list[RawJob]:
    jobs = []
    for item in _xml(content).iter("item"):
        text = lambda name, node=item: (node.findtext(name) or "").strip()  # noqa: E731
        company, separator, title = text("title").partition(": ")
        url = text("link").split("?")[0]
        region = text("region")
        expires = text("expires_at")
        jobs.append(
            RawJob(
                external_id=url.rstrip("/").rsplit("/", 1)[-1],
                title=title if separator else company,
                company=company if separator else "",
                location=f"Remote - {region}" if region else "Remote",
                description=html_to_text(text("description")),
                url=url,
                apply_url=url,
                is_remote=True,
                posted_at=parsedate_to_datetime(text("pubDate")) if text("pubDate") else None,
                expires_at=parsedate_to_datetime(expires) if expires else None,
            )
        )
    return jobs


def parse_feed(content: bytes, company: str) -> list[RawJob]:
    """Any RSS or Atom feed of vacancies, such as a government department's or an employer's."""
    root = _xml(content)
    jobs = []
    for item in [*root.iter("item"), *root.iter(f"{ATOM}entry")]:
        link = item.find(f"{ATOM}link")
        url = (item.findtext("link") or (link.get("href") if link is not None else "") or "").strip()
        body = item.findtext("description") or item.findtext(f"{ATOM}summary") or item.findtext(f"{ATOM}content") or ""
        title = (item.findtext("title") or item.findtext(f"{ATOM}title") or "").strip()
        if title and url:
            jobs.append(
                RawJob(
                    external_id=(item.findtext("guid") or item.findtext(f"{ATOM}id") or url).strip()[:200],
                    title=title,
                    company=company,
                    location="",
                    description=html_to_text(body) or title,
                    url=url,
                    apply_url=url,
                )
            )
    return jobs


def parse_jobbank_feed(content: bytes) -> list[RawJob]:
    jobs = []
    for entry in _xml(content).iter(f"{ATOM}entry"):
        summary = html_to_text((entry.findtext(f"{ATOM}summary") or "").replace("<strong>", "\n<strong>"))
        fields = dict(line.split(":", 1) for line in summary.splitlines() if ":" in line)
        link = entry.find(f"{ATOM}link")
        if link is None:
            continue
        url = link.get("href", "")
        jobs.append(
            RawJob(
                external_id=url.rstrip("/").rsplit("/", 1)[-1],
                title=(entry.findtext(f"{ATOM}title") or "").strip().capitalize(),
                company=fields.get("Employer", "").strip(),
                location=f"{fields.get('Location', '').strip()}, Canada".lstrip(", "),
                description="",
                url=url,
                apply_url=url,
                country="CA",
                posted_at=iso_datetime(entry.findtext(f"{ATOM}updated")),
            )
        )
    return jobs


def jobbank_detail(page: str, stub: RawJob) -> RawJob | None:
    soup = BeautifulSoup(page, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "form"]):
        tag.decompose()
    for tag in soup.find_all(["span", "dt", "dd"]):
        tag.insert(0, " ")  # Job Bank puts labels and values in adjacent elements
        tag.append(" ")
    text = html_to_text(str(soup.find("main") or soup.body or soup))
    end = re.search(r"^(Show how to apply|Important notice|Report a problem)", text, re.M)
    text = text[: end.start()] if end else text
    until = re.search(r"Advertised until\s*\n?\s*(\d{4}-\d{2}-\d{2})", html_to_text(str(soup)))
    if until:
        text += f"\nAdvertised until {until[1]}"
    if len(text) < 300:
        return None
    stub.description = text[:20000]
    stub.is_remote = bool(re.search(r"^Remote work\b|work location\s*\n?\s*remote|100% remote", text, re.I | re.M))
    return stub


def jobbank(term: str, known: set[str]) -> list[RawJob]:
    url = f"https://www.jobbank.gc.ca/jobsearch/feed/jobSearchRSSfeed?searchstring={quote(term)}&sort=D"
    stubs = parse_jobbank_feed(_get(url).content)
    return _details(stubs, known, lambda stub: jobbank_detail(_get(stub.url).text, stub))


SMARTRECRUITERS = "https://api.smartrecruiters.com/v1/companies/{company}/postings"


def _smartrecruiters_place(location: dict) -> str:
    return location.get("fullLocation") or ", ".join(p for p in (location.get("city"), location.get("region")) if p)


def smartrecruiters_job(data: dict, company: str) -> RawJob:
    """One posting from the public Posting API. The company's own introduction is left out of the description."""
    sections = (data.get("jobAd") or {}).get("sections") or {}
    parts = []
    for key in ("jobDescription", "qualifications", "additionalInformation"):
        section = sections.get(key) or {}
        if section.get("text"):
            parts += [section.get("title", ""), html_to_text(section["text"])]
    location = data.get("location") or {}
    return RawJob(
        external_id=str(data["id"]),
        title=data["name"],
        company=company or (data.get("company") or {}).get("name", ""),
        location=_smartrecruiters_place(location),
        description="\n".join(p for p in parts if p),
        url=data.get("postingUrl", ""),
        apply_url=data.get("applyUrl", ""),
        is_remote=bool(location.get("remote")),
        country=(location.get("country") or "").upper()[:2],
        posted_at=iso_datetime(data.get("releasedDate")),
    )


def smartrecruiters(identifier: str, company: str, known: set[str]) -> list[RawJob]:
    """Every listed posting. The details of new ones are read a few at a time, on this and later runs."""
    base = SMARTRECRUITERS.format(company=quote(identifier, safe=""))
    rows: list[dict] = []
    while len(rows) < 1000:
        page = _get(f"{base}?limit=100&offset={len(rows)}").json()
        rows += page["content"]
        if not page["content"] or len(rows) >= page["totalFound"]:
            break
    stubs = [
        RawJob(
            external_id=str(r["id"]),
            title=r["name"],
            company=company or r["company"]["name"],
            location=_smartrecruiters_place(r.get("location") or {}),
            description="",
            url=f"https://jobs.smartrecruiters.com/{quote(identifier, safe='')}/{quote(str(r['id']), safe='')}",
        )
        for r in rows
    ]
    return _details(stubs, known, lambda stub: smartrecruiters_job(_get(f"{base}/{quote(stub.external_id, safe='')}").json(), company))


def parse_recruitee(data: dict, company: str) -> list[RawJob]:
    """The public Careers Site API, which returns every published offer in one response."""
    jobs = []
    for item in data["offers"]:
        if item.get("status", "published") != "published":
            continue
        parts = [html_to_text(item.get("description", ""))]
        if item.get("requirements"):
            parts += ["Requirements", html_to_text(item["requirements"])]
        salary = item.get("salary") or {}
        if salary.get("min") and salary.get("currency"):
            top = f" - {salary['max']}" if salary.get("max") else ""
            parts.append(f"Salary: {salary['currency']} {salary['min']}{top} per {salary.get('period') or 'year'}")
        remote = bool(item.get("remote"))
        place = item.get("location", "")
        jobs.append(
            RawJob(
                external_id=str(item["id"]),
                title=item["title"],
                company=company or item.get("company_name", ""),
                location=f"Remote - {place}" if remote and place else place or ("Remote" if remote else ""),
                description="\n".join(p for p in parts if p),
                url=item["careers_url"],
                apply_url=item.get("careers_apply_url", ""),
                is_remote=remote,
                country=(item.get("country_code") or "")[:2],
                posted_at=iso_datetime(str(item.get("published_at", "")).replace(" UTC", "+00:00")),
                expires_at=iso_datetime(str(item["close_at"]).replace(" UTC", "+00:00")) if item.get("close_at") else None,
            )
        )
    return jobs


OSC_URL = "https://osc.gov.jm/index.php/government-of-jamaica-job-listing/"


def parse_osc_listing(page: str) -> list[RawJob]:
    """Office of the Services Commissions: one PDF circular per vacancy, titled 'Post – Organisation'."""
    jobs = []
    for link in BeautifulSoup(page, "html.parser").find_all("a", href=True):
        url = urljoin(OSC_URL, str(link["href"]))
        if "/wp-content/uploads/" not in url or not url.lower().endswith(".pdf"):
            continue
        parts = re.split(r"\s+[–—-]\s+", " ".join(link.get_text().split()), maxsplit=1)
        if len(parts) == 2:
            jobs.append(
                RawJob(
                    external_id=url.rsplit("/", 1)[-1][:200],
                    title=parts[0],
                    company=parts[1],
                    location="Jamaica",
                    description="",
                    url=url,
                    apply_url=url,
                    country="JM",
                )
            )
    return jobs


def jamaica_osc(known: set[str]) -> list[RawJob]:
    from apps.documents.files import extract_text

    def read(stub):
        text, _ = extract_text("pdf", _get(stub.url, max_bytes=5 * 1024 * 1024).content)
        if len(text) < 200:
            return None
        # Government circulars quote pay without a currency; it is Jamaican dollars.
        stub.description = re.sub(r"(?<![A-Za-z$])\$(?=\s?\d)", "J$", text)[:20000]
        return stub

    return _details(parse_osc_listing(_get(OSC_URL).text), known, read)


JOB_PATH = re.compile(r"/(jobs?|careers?|vacanc(y|ies)|openings?|positions?|opportunit(y|ies))(/|-)[^/?#]{3,}", re.I)


def posting_links(page: str, base: str) -> list[str]:
    host = urlparse(base).netloc
    found = {}
    for link in BeautifulSoup(page, "html.parser").find_all("a", href=True):
        url = urljoin(base, str(link["href"])).split("#")[0]
        if urlparse(url).netloc == host and url.rstrip("/") != base.rstrip("/") and JOB_PATH.search(urlparse(url).path):
            found[url] = link.get_text(" ", strip=True)
    return list(found)


def careers(start: str, company: str, known: set[str]) -> list[RawJob]:
    """An employer's own careers page. Only schema.org JobPosting data is trusted to be a vacancy."""
    allowed, _ = robots(start)
    if not allowed:
        raise SourceError("The site's robots.txt does not permit reading that page")
    page = _get(start).text

    def read(stub):
        posting = job_posting(_get(stub.url).text, stub.url)
        if posting:
            posting.external_id, posting.company = stub.external_id, posting.company or company
        return posting

    on_page = []
    for script in BeautifulSoup(page, "html.parser").find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except ValueError:
            continue
        for item in data if isinstance(data, list) else data.get("@graph", [data]):
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                url = urljoin(start, item.get("url") or start)
                wrapper = f'<script type="application/ld+json">{json.dumps(item)}</script>'
                if posting := job_posting(wrapper, url):
                    posting.external_id = (
                        str((item.get("identifier") or {}).get("value") or url + "#" + posting.title)[:200]
                        if isinstance(item.get("identifier"), dict)
                        else (url + "#" + posting.title)[:200]
                    )
                    posting.company = posting.company or company
                    on_page.append(posting)
    stubs = [RawJob(external_id=u[:200], title="", company=company, location="", description="", url=u) for u in posting_links(page, start)]
    return on_page + _details(stubs, known, read)
