"""The browser extension, loaded into a real Chromium, against local mock recruitment pages.

The copy under test differs from the shipped one in two ways only: it is granted the two loopback hosts up front (an
automated browser cannot press the toolbar button or answer a permission prompt) and it has an empty service worker so
the test can learn its ID.
"""

import json
import os
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import expect, sync_playwright

from apps.api.extension import issue_token
from apps.applications.models import Application
from apps.core.demo import seed

SOURCE = Path(__file__).resolve().parent.parent / "extension"
DESCRIPTION = "Support Linux servers and write Bash scripts. Requirements: Linux, Bash. Work remotely from anywhere in the world."
POSTING = json.dumps(
    {
        "@type": "JobPosting",
        "title": "Linux Support Engineer",
        "hiringOrganization": {"name": "Acme Hosting"},
        "jobLocationType": "TELECOMMUTE",
        "description": f"<p>{DESCRIPTION}</p>",
    }
)
FORMS = {
    "/labelled": f"""<script type="application/ld+json">{POSTING}</script><h1>Linux Support Engineer</h1>
<form method="post"><label for="a">First name</label><input id="a" name="a" required><label for="b">Last name</label><input id="b" required>
<label for="c">Email address</label><input id="c" type="email" required><label for="d">Resume/CV</label><input id="d" type="file" required>
<label for="e">Cover letter</label><textarea id="e"></textarea><button>Submit application</button></form>""",
    "/wrapped": """<meta property="og:site_name" content="Acme Hosting"><h1>Linux Support Engineer</h1><main>Support Linux servers with Bash.</main>
<form method="post"><label>Your name <input name="n"></label><input placeholder="Phone number"><input aria-label="Email" value="mine@kept.example">
<label>Are you willing to work weekends?<textarea name="q"></textarea></label>
<label>Gender <select name="g"><option value="">Choose</option><option>Female</option><option>Male</option></select></label>
<label><input type="checkbox" required name="consent"> I certify this is true</label><input type="password" name="password">
<div class="g-recaptcha" data-sitekey="x"></div><button>Send</button></form>""",
}


class Handler(BaseHTTPRequestHandler):
    posted: list = []

    def do_GET(self):
        if self.path not in FORMS:
            self.send_error(404)
            return
        body = f"<!doctype html><html><head><meta charset='utf-8'><title>Careers</title></head><body>{FORMS[self.path]}</body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode())

    def do_POST(self):
        self.posted.append(self.path)
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def site():
    Handler.posted = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.fixture
def extension(tmp_path, transactional_db, settings):
    os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "1"
    copy = tmp_path / "extension"
    shutil.copytree(SOURCE, copy)
    manifest = json.loads((copy / "manifest.json").read_text())
    manifest["host_permissions"] = ["http://127.0.0.1/*", "http://localhost/*"]
    manifest["background"] = {"service_worker": "test_id.js"}
    (copy / "manifest.json").write_text(json.dumps(manifest))
    (copy / "test_id.js").write_text("")
    with sync_playwright() as playwright:
        try:
            context = playwright.chromium.launch_persistent_context(
                str(tmp_path / "profile"),
                channel=None if settings.CHROMIUM_EXECUTABLE else "chromium",
                executable_path=settings.CHROMIUM_EXECUTABLE or None,
                args=[f"--disable-extensions-except={copy}", f"--load-extension={copy}"],
            )
            worker = context.service_workers[0] if context.service_workers else context.wait_for_event("serviceworker", timeout=15_000)
        except PlaywrightError:
            pytest.skip("Chromium with extension support is not available")
        context.set_default_timeout(20_000)
        yield context, f"chrome-extension://{worker.url.split('/')[2]}"
        context.close()
    os.environ.pop("DJANGO_ALLOW_ASYNC_UNSAFE", None)


def open_popup(context, base, target):
    popup = context.new_page()
    popup.goto(f"{base}/options.html")
    tab = popup.evaluate("async (url) => (await chrome.tabs.query({})).find((t) => t.url === url).id", target.url)
    popup.goto(f"{base}/popup.html?tab={tab}")
    return popup


def test_pair_assess_prepare_and_fill_without_submitting(extension, site, live_server, user, org):
    context, base = extension
    candidate = seed(org)[0]
    token = issue_token(user, "test")

    options = context.new_page()
    options.goto(f"{base}/options.html")
    options.fill("#server", live_server.url)
    options.fill("#token", token)
    options.click("text=Connect")
    expect(options.locator("#status")).to_contain_text(f"Connected as {user.email}")

    job_page = context.new_page()
    job_page.goto(f"{site}/labelled")
    popup = open_popup(context, base, job_page)
    popup.select_option("#candidate", str(candidate.pk))
    popup.click("#analyze")
    expect(popup.locator("#result")).to_contain_text("Linux Support Engineer at Acme Hosting")
    expect(popup.locator("#result")).to_contain_text("Eligibility:")
    popup.click("#save")
    expect(popup.locator("#status")).to_contain_text("Vacancy saved")
    popup.click("#prepare")
    # Tailoring loads the models on first use; allow for a busy machine.
    expect(popup.locator("#status")).to_contain_text("REVIEW_REQUIRED", timeout=30_000)
    popup.click("#fill")
    expect(popup.locator("#status")).to_contain_text("then submit on the page")

    assert job_page.input_value("#a") == candidate.full_name.split()[0]
    assert job_page.input_value("#c") == candidate.email
    assert job_page.evaluate("document.getElementById('d').files[0].name").endswith(".pdf")
    assert job_page.input_value("#e")
    assert Handler.posted == [], "the extension must never submit"

    # A differently built form: wrapping labels, placeholders, a CAPTCHA, a protected question and a declaration.
    other = context.new_page()
    other.goto(f"{site}/wrapped")
    popup = open_popup(context, base, other)
    popup.click("#analyze")
    expect(popup.locator("#result")).to_contain_text("Complete it yourself")
    expect(popup.locator("#result")).to_contain_text("You have applied or started before")
    popup.click("#fill")
    expect(popup.locator("#status")).to_contain_text("For you:")
    assert other.input_value("[name=n]") == candidate.full_name
    assert other.input_value("[placeholder='Phone number']") == candidate.phone
    assert other.input_value("[aria-label=Email]") == "mine@kept.example"
    assert other.input_value("[name=g]") == "" and other.input_value("[name=password]") == ""
    assert not other.is_checked("[name=consent]") and Handler.posted == []

    popup.fill("#reference", "ACME-1")
    popup.click("#submitted")
    expect(popup.locator("#status")).to_contain_text("AWAITING_RESPONSE")
    assert Application.objects.get(candidate=candidate, job__company="Acme Hosting").confirmation_reference == "ACME-1"


def test_tokens_are_limited_revocable_and_not_general_api_keys(client, user, other_user, org):
    candidate = seed(org)[0]
    token = issue_token(user, "t")
    headers = {"authorization": f"Extension {token}"}
    assert client.get("/api/v1/extension/me/", headers=headers).status_code == 200
    assert client.get("/api/v1/candidates/", headers=headers).status_code in (401, 403)
    stranger = {"authorization": f"Extension {issue_token(other_user, 's')}"}
    assert client.get(f"/api/v1/extension/applications/?candidate={candidate.pk}", headers=stranger).status_code == 403
    client.force_login(user)
    record = user.extension_tokens.get()
    assert record.digest != token
    client.post("/settings/extension/", {"revoke": record.pk})
    client.logout()
    assert client.get("/api/v1/extension/me/", headers=headers).status_code == 401


def test_the_packaged_extension_is_reproducible(tmp_path):
    from scripts.build_extension import build

    first = build(tmp_path / "a").read_bytes()
    assert first == build(tmp_path / "b").read_bytes() and len(first) > 1000
