"""M19: one candidate from uploaded resume to confirmed submission, through the interface.

The vacancy is published by a local stand-in employer site, which also receives the application. Two substitutions
make that possible: the public-address check admits that one local host, and the submission worker is run in-process.

Set CP_SCREENSHOTS=<directory> to save screenshots and acceptance.json there.
"""

import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from django.core import mail
from django.db import connection

from apps.applications import engine
from apps.applications.models import Application
from apps.core import net
from apps.notifications import service as notifications
from apps.resumes.render import html_to_pdf
from tests.mock_site import server as mock_site
from tests.test_browser import browser, sign_in, world  # noqa: F401 - fixtures

INPUTS = Path(__file__).resolve().parent.parent / "fixtures" / "acceptance"


class EmployerSite(mock_site.Handler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/robots.txt":
            return self._send(b"User-agent: *\nAllow: /\n")
        if path == "/careers":
            posting = json.loads((INPUTS / "vacancy.json").read_text())
            posting["url"] = f"http://127.0.0.1:{self.server.server_port}/simple"
            return self._send(mock_site.page(f'<script type="application/ld+json">{json.dumps(posting)}</script>'))
        return super().do_GET()


def test_resume_to_confirmed_application(browser, world, queued, settings, monkeypatch, tmp_path, django_capture_on_commit_callbacks):  # noqa: F811
    server = ThreadingHTTPServer(("127.0.0.1", 0), EmployerSite)
    server.submissions = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    employer = f"http://127.0.0.1:{server.server_port}"
    settings.AUTOMATION_ALLOWED_HOSTS = [f"127.0.0.1:{server.server_port}"]
    public_only = net.check_public_url
    monkeypatch.setattr(net, "check_public_url", lambda url: url if url.startswith(employer + "/") else public_only(url))

    b, page, record = browser, browser.page, {}
    sign_in(b)

    # Upload, extract, verify
    b.go("/candidates/new/")
    page.fill("[name=full_name]", "Marsha-Gay Campbell")
    page.fill("[name=country]", "JM")
    b.click("Save")
    profile = urlsplit(page.url).path
    upload = tmp_path / "marsha-gay-campbell.pdf"
    body = (INPUTS / "resume.txt").read_text().replace("&", "&amp;").replace("<", "&lt;")
    upload.write_bytes(html_to_pdf(f"<pre style='font: 10pt sans-serif; white-space: pre-wrap'>{body}</pre>"))
    page.set_input_files("input[name=files]", str(upload))
    b.click("Upload and extract")
    if "Review extraction" not in b.text():
        b.follow(upload.name)
    b.shot("1-review-extraction")
    b.click("Merge into master profile")
    b.go(profile)
    text = b.text()
    for expected in ("Logistics Coordinator", "Blue Harbour Freight (fictional)", "Dispatch Clerk", "Supply Chain Management", "Defensive"):
        assert expected in text, expected
    assert "Customer service" in text
    b.shot("2-verified-profile")

    # Discover, eligibility, match
    b.go("/jobs/")
    page.select_option("[name=kind]", "careers")
    page.fill("[name=identifier]", f"{employer}/careers")
    b.click("Add source")
    b.click("Sync now")
    b.go(profile)
    b.click("Match open jobs")
    b.go("/jobs/")
    b.follow("Supply Chain Officer")
    job_page = urlsplit(page.url).path
    b.shot("3-discovered-and-matched")

    # Policy: a real (not dry-run) submission for this candidate
    b.go(profile)
    b.follow("Application policy")
    page.set_checked("[name=dry_run]", False)
    b.click("Save")

    # Tailor, ATS check, cover letter, prepare
    b.go(job_page)
    with page.expect_navigation():
        page.locator(".card:has-text('Marsha-Gay Campbell')").get_by_role("button", name="Prepare application").click()
    application_page = urlsplit(page.url).path
    application = Application.objects.select_related("cover_letter", "resume_version").get(pk=application_page.strip("/").split("/")[-1])
    record["eligibility"], record["match_score"] = application.eligibility, application.match_score
    record["ats_estimate_before"] = application.report.get("original_score")
    record["ats_estimate_after"] = application.report.get("optimised_score")
    record["missing_qualifications"] = application.report.get("missing_qualifications")
    assert application.eligibility in ("ELIGIBLE", "LIKELY_ELIGIBLE"), application.eligibility
    # Nothing the candidate does not have was written into the documents.
    written = json.dumps(application.resume_version.content) + application.cover_letter.text
    assert not re.search(r"\bSAP\b|forklift", written, re.I)
    b.shot("4-prepared-application")

    # Approve, submit to the test site, confirm
    with django_capture_on_commit_callbacks(execute=True):
        b.click("Approve")
    assert queued == [str(application.pk)], (queued, b.text())

    def worker():
        try:
            return engine.submit(application.pk)
        finally:
            connection.close()

    with ThreadPoolExecutor(1) as pool:
        record["submission_result"] = pool.submit(worker).result()
    assert record["submission_result"] == "confirmed"
    received = server.submissions[-1]
    assert received["fields"]["full_name"] == "Marsha-Gay Campbell"
    assert received["files"]["resume"][1].startswith(b"%PDF") and "cover" in received["files"]
    assert all("Marsha" in name for name, _ in received["files"].values()), received["files"].keys()
    record["site_received"] = {"fields": sorted(received["fields"]), "files": sorted(f[0] for f in received["files"].values())}

    b.go(application_page)
    application.refresh_from_db()
    record["state"], record["reference"] = application.state, application.confirmation_reference
    assert application.state == "AWAITING_RESPONSE" and application.confirmation_reference in b.text()
    b.shot("5-confirmed")

    # Notification and dashboard
    notifications.deliver_pending()
    sent = [m for m in mail.outbox if "Confirmation reference: " + application.confirmation_reference in m.body]
    assert sent and sent[0].to == ["owner@example.com"]
    record["notification"] = {"subject": sent[0].subject, "attachments": len(sent[0].attachments)}
    b.go("/notifications/")
    b.shot("6-notification")
    b.go("/")
    b.shot("7-dashboard")
    assert not b.errors, "\n".join(b.errors)
    server.shutdown()
    if shots := os.environ.get("CP_SCREENSHOTS"):
        Path(shots, "acceptance.json").write_text(json.dumps(record, indent=2) + "\n")
