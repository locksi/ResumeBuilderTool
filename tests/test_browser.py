"""Browser acceptance: every page and the main actions, in a real Chromium against a live server, synthetic data only.

Set CP_SCREENSHOTS=<directory> to save screenshots. Needs the Playwright Chromium; skipped without it.
"""

import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from django.urls import Resolver404, resolve
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import expect, sync_playwright

from apps.applications import engine
from apps.core.demo import seed

SHOTS = os.environ.get("CP_SCREENSHOTS", "")
VIEWPORTS = {"desktop": (1366, 900), "tablet": (820, 1180), "mobile": (390, 844)}
PASSWORD = "correct-horse-battery"
RESUME = """Jordan Ellis
jordan.ellis@example.com | +1 876 555 0142

Summary
Office administrator in Mandeville.

Work Experience
Records Clerk — Harbour Legal (fictional)
January 2021 - Present
- Maintained client files and scheduled appointments.
- Entered invoices into the accounts system.

Education
Diploma in Business Administration, Northern Caribbean University, 2020

Skills
Data Entry, Customer Service, Microsoft Office, Scheduling
"""
EML = (
    "From: recruiter@northwind.example\nTo: me@example.com\nSubject: Interview - Infrastructure Engineer\nMessage-ID: <a@b>\n\n"
    "We would like to invite you to an interview for the Infrastructure Engineer role at Northwind Cloud.\n"
)
# Pages that are not part of the product interface being checked.
SKIP_LINKS = re.compile(r"/(admin|api|logout|download|export|email-draft|documents/[0-9a-f-]+/$)|\.(pdf|docx)$|/evidence/")


class Browser:
    def __init__(self, page, base):
        self.page, self.base = page, base
        self.errors: list[str] = []
        self.visited: set[str] = set()
        page.on("console", lambda m: self.errors.append(f"{page.url}: {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: self.errors.append(f"{page.url}: {e}"))
        page.on("request", self._seen)
        page.on(
            "response",
            lambda r: self.errors.append(f"{r.status} {r.url}") if r.status >= 400 and r.url.startswith(base) else None,
        )

    def _seen(self, request):
        if request.url.startswith(self.base):
            try:
                self.visited.add(resolve(urlsplit(request.url).path).url_name or "")
            except Resolver404:
                pass

    def go(self, path):
        self.page.goto(self.base + path)

    def click(self, name, **kwargs):
        with self.page.expect_navigation():
            self.page.get_by_role("button", name=name, **kwargs).first.click()

    def follow(self, name):
        with self.page.expect_navigation():
            self.page.get_by_role("link", name=name, exact=True).first.click()

    def download(self, locator) -> bytes:
        with self.page.expect_download() as info:
            locator.click()
        return Path(info.value.path()).read_bytes()

    def shot(self, name):
        if SHOTS:
            Path(SHOTS).mkdir(parents=True, exist_ok=True)
            self.page.screenshot(path=f"{SHOTS}/{name}.png", full_page=False)

    def text(self):
        return self.page.inner_text("main")


def _links(page) -> set[str]:
    return set(page.eval_on_selector_all("a[href^='/']", "els => els.map(e => e.getAttribute('href'))"))


def _layout_problems(page) -> list[str]:
    return page.evaluate(
        """() => {
        const out = [];
        if (document.documentElement.scrollWidth > window.innerWidth + 1) out.push('page scrolls sideways');
        for (const e of document.querySelectorAll('main input:not([type=hidden]), main select, main textarea')) {
          if (!e.offsetParent) continue;
          const named = (e.labels && e.labels.length) || e.getAttribute('aria-label') || e.placeholder;
          if (!named) out.push('unlabelled ' + e.name);
        }
        return out;
      }"""
    )


@pytest.fixture
def world(transactional_db, settings):
    os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "1"  # Playwright's event loop shares the test's thread
    from apps.accounts.services import current_organization, register_user

    user = register_user("owner@example.com", PASSWORD)
    user.is_staff = True
    user.save()
    register_user("colleague@example.com", PASSWORD)
    candidates = seed(current_organization(user))
    job = user.memberships.first().organization.jobs.get(title="Infrastructure Engineer")
    application = engine.prepare(engine.create_application(candidates[0], job))
    yield {"user": user, "alex": candidates[0], "job": job, "application": application}
    os.environ.pop("DJANGO_ALLOW_ASYNC_UNSAFE", None)


@pytest.fixture
def browser(live_server, world, settings):
    os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "1"
    with sync_playwright() as playwright:
        try:
            chromium = playwright.chromium.launch(executable_path=settings.CHROMIUM_EXECUTABLE or None)
        except PlaywrightError:
            pytest.skip("Chromium is not available")
        page = chromium.new_page(viewport={"width": 1366, "height": 900}, accept_downloads=True)
        page.set_default_timeout(15_000)
        driver = Browser(page, live_server.url)
        yield driver
        if log := os.environ.get("CP_VISITED"):
            with open(log, "a") as handle:
                handle.write("\n".join(sorted(driver.visited)) + "\n")
        chromium.close()


def sign_in(b: Browser, email="owner@example.com"):
    b.go("/accounts/login/")
    b.page.fill("input[name=email], input[name=username]", email)
    b.page.fill("input[type=password]", PASSWORD)
    b.click(re.compile("sign in|log in", re.I))


def test_every_page_renders_cleanly_at_three_sizes_and_in_both_themes(browser, world):
    b = browser
    sign_in(b)
    b.go("/")
    queue, seen, failures = {"/", "/screening/", "/candidates/new/"} | _links(b.page), set(), []
    kinds: set[str] = set()
    while queue:
        link = queue.pop()
        path = urlsplit(link).path
        if link in seen or SKIP_LINKS.search(path):
            continue
        seen.add(link)
        # Detail pages of one kind are alike; checking two of each keeps the crawl bounded.
        kind = re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27}", ":id", path)
        if sum(k.startswith(kind + "#") for k in kinds) >= 2:
            continue
        kinds.add(f"{kind}#{len(kinds)}")
        for size, (width, height) in VIEWPORTS.items():
            b.page.set_viewport_size({"width": width, "height": height})
            b.go(link)
            failures += [f"{size} {link}: {p}" for p in _layout_problems(b.page)]
        queue |= _links(b.page)
    assert len(kinds) > 25, f"the crawl only reached {len(kinds)} pages"

    b.page.set_viewport_size({"width": 390, "height": 844})
    b.go("/")
    expect(b.page.locator("#sidebar")).to_be_hidden()
    b.page.click("#menu")
    expect(b.page.locator("#sidebar")).to_be_visible()
    b.shot("mobile-menu")
    b.page.set_viewport_size({"width": 1366, "height": 900})
    b.go("/")
    b.page.set_viewport_size({"width": 390, "height": 844})
    for name, path in (("mobile-jobs", "/jobs/"), ("mobile-application", f"/applications/{world['application'].pk}/")):
        b.go(path)
        b.shot(name)
    b.page.set_viewport_size({"width": 1366, "height": 900})
    b.go("/")
    items = b.page.eval_on_selector_all("#sidebar a", "els => els.map(e => e.getAttribute('href'))")
    assert len(items) >= 18
    light = b.page.evaluate("getComputedStyle(document.body).backgroundColor")
    b.shot("dashboard-light")
    b.page.click("#theme")
    assert b.page.evaluate("getComputedStyle(document.body).backgroundColor") != light
    b.go("/jobs/")  # the choice is remembered
    assert b.page.evaluate("document.documentElement.classList.contains('dark')")
    b.shot("jobs-dark")
    assert not failures, "\n".join(failures)
    assert not b.errors, "\n".join(b.errors[:20])


def test_candidate_to_resume_to_application_through_the_interface(browser, world, tmp_path):
    b, page = browser, browser.page
    sign_in(b)

    # Candidate profile, sections, consent, access
    b.go("/candidates/")
    b.follow("New candidate")
    page.fill("[name=full_name]", "Jordan Ellis")
    page.fill("[name=country]", "JM")
    b.click("Save")
    profile = urlsplit(page.url).path
    page.locator("a[href$='/skills/new/']").click()
    page.fill("[name=name]", "Filing")
    b.click("Save")
    page.get_by_role("link", name="Filing").click()
    b.click("Delete")
    assert "Filing" not in b.text()
    page.locator("form[action$='/consent/email_monitoring/'] button").click()
    expect(page.locator("form[action$='/consent/email_monitoring/'] button")).to_have_text("Revoke")
    page.fill("[name=email][aria-label='Their account email']", "colleague@example.com")
    b.click("Give access")
    assert "colleague@example.com" in b.text()
    b.click("Remove")

    # Upload, review, merge, download
    source = tmp_path / "jordan.txt"
    source.write_text(RESUME)
    page.set_input_files("input[name=files]", str(source))
    b.click("Upload and extract")
    if "Review extraction" not in b.text():
        b.follow("jordan.txt")
    b.shot("review-extraction")
    b.click("Merge into master profile")
    b.go(profile)
    assert "Records Clerk" in b.text() and "Harbour Legal (fictional)" in b.text()
    assert b.download(page.get_by_role("link", name="download")).startswith(b"Jordan Ellis")
    b.shot("candidate-profile")

    # Preferences, policy and stored answers
    b.follow("Job preferences")
    b.click("Save")
    b.follow("Application policy")
    b.click("Save")
    b.follow("Screening answers")
    page.fill("[name=question]", "What is your notice period?")
    page.fill("[name=answer]", "Two weeks")
    b.click("Save answer")
    b.follow("Edit")
    b.click("Save answer")
    b.click("Delete")
    assert "No stored answers" in b.text()

    # Resume builder: create, autosave, reorder, add, version, export, compare, restore
    b.go("/resumes/")
    page.select_option("[name=candidate]", label="Jordan Ellis")
    page.fill("[name=name]", "Jordan general")
    b.click("Build from profile")
    editor = urlsplit(page.url).path
    with page.expect_response(lambda r: "autosave" in r.url):
        page.fill("[name=headline]", "Records and office administration")
        page.press("[name=headline]", "Tab")
    page.fill("[name=new_title]", "Volunteering")
    b.click("Add section")
    page.get_by_role("button", name="Move up").last.click()
    page.wait_for_load_state()
    b.click("Reword bullets with AI")
    assert "Simulated AI" in b.text()
    b.click("Draft summary with AI")
    page.fill("[name=note]", "Second version")
    b.click("Save version")
    assert "Second version" in b.text()
    b.shot("resume-editor")
    assert b.download(page.get_by_role("link", name="PDF").first).startswith(b"%PDF")
    assert b.download(page.get_by_role("link", name="DOCX").first).startswith(b"PK")
    for fmt in ("TXT", "MD", "JSON"):
        assert b.download(page.get_by_role("link", name=fmt, exact=True).first)
    b.follow("Compare")
    b.go(editor)
    b.click("Restore")

    # Jobs: paste, filter, save, exclude, similar, interview prep
    b.go("/jobs/")
    paste = page.locator("form:has(textarea[name=description])")
    paste.locator("[name=title]").fill("Records Officer")
    paste.locator("[name=company]").fill("Blue Mountain Trust (fictional)")
    paste.locator("[name=location]").fill("Mandeville, Jamaica")
    paste.locator("[name=description]").fill("Requirements\n- Data Entry\n- Customer Service\nAre you able to start within two weeks?")
    b.click("Save pasted job")
    job_page = urlsplit(page.url).path
    b.click("Save", exact=True)
    b.click("Unsave")
    b.click("Exclude")
    b.click("Include again")
    b.go("/jobs/")
    page.fill("input[name=q]", "Records")
    page.select_option("[name=market]", "jamaica")
    page.select_option("[name=sort]", "title")
    b.click("Filter")
    assert "Records Officer" in b.text() and "Maple Grid" not in b.text()
    b.go(profile)
    b.click("Match open jobs")
    b.go("/jobs/recommended/")
    b.go("/preparation/")
    b.go(job_page)
    b.shot("job-detail")
    page.locator(".card:has-text('Jordan Ellis')").get_by_role("link", name="Interview prep").click()
    b.click("Suggest more questions with AI")

    # Application: prepare, cover letter edit and export, assisted hand-off, status, messages
    b.go(job_page)
    with page.expect_navigation():
        page.locator(".card:has-text('Jordan Ellis')").get_by_role("button", name="Prepare application").click()
    application_page = urlsplit(page.url).path
    assert "REVIEW_REQUIRED" in b.text() and "Apply yourself" in b.text()
    b.shot("assisted-application")
    assert b.download(page.get_by_role("link", name="Resume", exact=True)).startswith(b"%PDF")
    b.follow("Open cover letter")
    page.fill("[name=text]", page.input_value("[name=text]") + "\n\nI look forward to hearing from you.")
    b.click("Save edits as new version")
    page.select_option("[name=style]", "concise")
    b.click(re.compile("Regenerate|Generate", re.I))
    b.go("/letters/")
    page.locator("main table a").first.click()
    for link in page.locator("a[href*='/export/']").all():
        assert b.download(link)
    b.go(application_page)
    b.click("Prepare again")
    proof = tmp_path / "receipt.png"
    proof.write_bytes(page.screenshot())
    page.fill("[name=reference]", "JM-7781")
    page.set_input_files("[name=proof]", str(proof))
    b.click("I applied myself")
    assert "AWAITING_RESPONSE" in b.text() and "JM-7781" not in b.errors
    assert b.download(page.get_by_role("link", name="attachment")).startswith(b"\x89PNG")
    page.select_option("[name=state]", "UNDER_REVIEW")
    b.click("Update status")
    b.click("Cancel / withdraw")
    assert "WITHDRAWN" in b.text()
    assert not b.errors, "\n".join(b.errors[:20])


def test_approval_messages_analytics_settings_and_deletion(browser, world, tmp_path):
    b, page = browser, browser.page
    sign_in(b)
    alex, application = world["alex"], world["application"]
    page_of = f"/applications/{application.pk}/"

    b.go("/applications/?queue=1")
    assert "Infrastructure Engineer" in b.text()
    b.go("/applications/")
    page.select_option("[name=state]", "REVIEW_REQUIRED")
    b.click(re.compile("Filter|Apply|Show", re.I))
    b.go(page_of)
    b.shot("application-review")
    b.click("Approve")
    assert "QUEUED" in b.text()
    engine.submit(application.pk)  # what the submission worker does; with no authorised host it hands back
    b.go(page_of)
    assert "REVIEW_REQUIRED" in b.text() and "Manual hand-off" in b.text()
    b.click("I applied myself")

    b.go(f"/candidates/{alex.pk}/")
    consent = page.locator("form[action$='/consent/email_monitoring/'] button")
    if consent.inner_text() == "Grant":
        consent.click()
        page.wait_for_load_state()
    b.go("/applications/messages/")
    eml = tmp_path / "invite.eml"
    eml.write_text(EML)
    page.select_option("[name=candidate]", str(alex.pk))
    page.set_input_files("[name=eml]", str(eml))
    b.click("Analyse")
    assert "Interview invitation" in b.text()
    b.shot("recruiter-messages")
    page.select_option("[name=candidate]", str(alex.pk))
    page.fill("[name=sender]", "hr@northwind.example")
    page.fill("[name=subject]", "Your application")
    page.fill("[name=body]", "Your application for the role is under review at Northwind Cloud.")
    b.click("Analyse")
    if page.get_by_role("button", name="Confirm and apply status").count():
        b.click("Confirm and apply status")

    b.go("/ats/")
    page.select_option("#job", str(world["job"].pk))
    page.select_option("#v", index=1)
    b.click("Analyse")
    page.select_option("#job", str(world["job"].pk))
    page.select_option("#v", index=1)
    page.check("[name=optimise]")
    b.click("Analyse")
    expect(page.get_by_role("heading", name=re.compile(r"Before .* after", re.I))).to_be_visible()
    b.shot("ats-before-after")
    upload = tmp_path / "cv.pdf"
    upload.write_bytes(__import__("apps.resumes.render", fromlist=["x"]).html_to_pdf("<h1>Jordan</h1><p>Data Entry</p>"))
    page.fill("#t", "Clerk")
    page.fill("#d", "Requirements\n- Data Entry")
    page.set_input_files("#f", str(upload))
    b.click("Analyse")

    b.go("/analytics/")
    page.select_option("[name=group]", index=1)
    b.click("Apply")
    assert b.download(page.get_by_role("button", name="CSV")).startswith(b"")
    assert b.download(page.get_by_role("button", name="XLSX")).startswith(b"PK")
    b.shot("analytics")
    b.go("/notifications/")
    b.shot("notifications")

    b.go("/settings/")
    b.click("Save")
    b.click("Set up")
    assert "authenticator" in b.text()
    b.go("/settings/ai/")
    page.locator("form:has(input[value=test])").first.get_by_role("button", name="Test connection").click()
    page.wait_for_load_state()
    b.click("Save limits")
    b.shot("ai-settings")
    b.go("/settings/email/")
    b.shot("email-settings")
    b.go("/administration/")
    b.click("Stop all submissions")
    assert "ON" in b.text()
    b.click("Allow submissions")

    b.go(f"/candidates/{alex.pk}/")
    assert b.download(page.get_by_role("link", name="Export data"))
    b.go("/candidates/")
    b.follow("Taylor Brown") if "Taylor Brown" in b.text() else page.locator("main table a").last.click()
    name = page.inner_text("h1").replace("synthetic demo", "").strip()
    b.follow("Delete…")
    page.fill("[name=confirm]", name)
    b.click("Delete permanently")
    assert name not in b.text()

    b.click("Sign out")
    b.follow("Create an account") if page.get_by_role("link", name="Create an account").count() else b.go("/accounts/register/")
    page.fill("[name=email]", "new.person@example.com")
    for field in page.locator("input[type=password]").all():
        field.fill("a-long-passphrase-42")
    b.click(re.compile("register|create|sign up", re.I))
    assert not b.errors, "\n".join(b.errors[:20])


def test_account_recovery_sources_mailboxes_and_email_drafts(browser, world, monkeypatch, settings):
    from django.core import mail

    from apps.accounts.services import encrypt
    from apps.jobs import ingest, sources
    from apps.notifications import service as notifications
    from apps.notifications.models import MailAccount
    from tests.conftest import consent, make_job

    b, page = browser, browser.page
    settings.SITE_URL = b.base
    settings.MAIL_PRIVATE_HOSTS = []

    def emailed_link() -> str:
        notifications.deliver_pending()  # what the beat task does
        links = [re.search(r"https?://\S+/accounts/\S+", m.body) for m in mail.outbox if m.to == ["second@example.com"]]
        return urlsplit([link for link in links if link][-1][0]).path

    # Register, confirm the address, reset the password, change it
    b.go("/accounts/register/")
    page.fill("[name=email]", "second@example.com")
    for field in page.locator("input[type=password]").all():
        field.fill("a-long-passphrase-42")
    b.click(re.compile("register|create|sign up", re.I))
    b.go(emailed_link())
    if page.get_by_role("button", name="Sign out").count():
        b.click("Sign out")
    b.go("/accounts/reset/")
    page.fill("[name=email]", "second@example.com")
    b.click(re.compile("reset|send", re.I))
    b.go(emailed_link())
    for field in page.locator("input[type=password]").all():
        field.fill("another-passphrase-77")
    b.click(re.compile("change|set|save", re.I))
    sign_in_as = "second@example.com"
    b.go("/accounts/login/")
    page.fill("input[name=email], input[name=username]", sign_in_as)
    page.fill("input[type=password]", "another-passphrase-77")
    b.click(re.compile("sign in|log in", re.I))
    b.go("/accounts/password/")
    fields = page.locator("input[type=password]").all()
    fields[0].fill("another-passphrase-77")
    for field in fields[1:]:
        field.fill("third-passphrase-88")
    b.click(re.compile("change|save", re.I))
    b.click("Sign out")

    sign_in(b)

    # Job sources: add, sync, stop submissions, remove
    listed = sources.RawJob(
        external_id="1", title="Feed Analyst", company="Feed Co", location="Kingston, Jamaica", description="SQL", url=""
    )
    monkeypatch.setattr(ingest, "fetch", lambda *args, **kwargs: [listed])
    b.go("/jobs/")
    page.select_option("[name=kind]", "rss")
    page.fill("[name=identifier]", "https://example.org/jobs.xml")
    b.click("Add source")
    b.click("Sync now")
    assert "Feed Analyst" in b.text()
    b.click("Stop submissions")
    b.click("Resume submissions")
    b.click("Remove")

    # Email application draft
    job = make_job(
        world["alex"].organization,
        title="Registry Clerk",
        description="Send your application to jobs@example.org.\nRequirements\n- Linux\n",
    )
    application = engine.prepare(engine.create_application(world["alex"], job))
    b.go(f"/applications/{application.pk}/")
    assert b"To: jobs@example.org" in b.download(page.get_by_role("link", name="Download an unsent email draft"))

    # Mailbox: a failing check is reported, disconnect removes the credential
    consent(world["alex"], "email_monitoring")
    MailAccount.objects.create(
        candidate=world["alex"], kind="imap", host="127.0.0.1", port=993, username="a", secret_encrypted=encrypt("x")
    )
    b.go("/settings/email/")
    b.click("Check now")
    assert "not a public one" in b.text()
    b.click("Disconnect")
    assert not MailAccount.objects.exists()
    assert not b.errors, "\n".join(b.errors[:20])


def test_limited_access_covers_one_candidate_and_errors_have_pages(browser, world, settings):
    from apps.candidates.models import Candidate

    b, page = browser, browser.page
    alex = world["alex"]
    sign_in(b)
    b.go(f"/candidates/{alex.pk}/")
    page.fill("[aria-label='Their account email']", "colleague@example.com")
    b.click("Give access")
    b.click("Sign out")
    sign_in(b, "colleague@example.com")
    b.go(f"/candidates/{alex.pk}/")  # their own workspace is empty; this candidate was shared with them
    assert alex.full_name in b.text() and "Who else can see" not in b.text()
    assert not b.errors, "\n".join(b.errors)
    other = Candidate.objects.exclude(pk=alex.pk).filter(organization=alex.organization).first()
    b.go(f"/candidates/{other.pk}/")
    assert "Page not found" in page.inner_text("body")
    b.go(f"/candidates/{alex.pk}/")
    b.click("Match open jobs")  # read-only grant
    assert "do not have access" in page.inner_text("body")


def test_phase_three_screens_fit_desktop_tablet_and_mobile(browser, world):
    from apps.applications import timeline  # noqa: F401 - the application page renders its timeline
    from apps.resumes import services

    b = browser
    resume = services.create_resume(world["alex"], "Review me", user=world["user"])
    services.propose(resume, world["job"], use_ai=False)
    pages = {
        "suggested-changes": f"/resumes/{resume.pk}/",
        "saved-searches": "/searches/",
        "application-timeline": f"/applications/{world['application'].pk}/",
        "analytics": "/analytics/",
        "ai-settings": "/settings/ai/",
        "extension-access": "/settings/extension/",
        "members": "/settings/members/",
        "account": "/settings/",
    }
    sign_in(b)
    failures = []
    for name, path in pages.items():
        for size, (width, height) in VIEWPORTS.items():
            b.page.set_viewport_size({"width": width, "height": height})
            b.go(path)
            failures += [f"{size} {path}: {p}" for p in _layout_problems(b.page)]
            b.shot(f"{name}-{size}")
    assert not failures, "\n".join(failures)
    assert not b.errors, "\n".join(b.errors[:20])
