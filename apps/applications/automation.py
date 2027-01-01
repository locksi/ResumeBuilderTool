"""Generic HTML form adapter (Playwright).

Runs only against hosts in AUTOMATION_ALLOWED_HOSTS. It never solves CAPTCHAs, never enters
credentials or one-time codes, and never disguises itself. Anything unexpected pauses for a person.
The browser runs inside an asyncio-marked thread, so database callbacks are run in a separate thread.
"""

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urljoin, urlparse

from django.conf import settings
from django.db import connections
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

TIMEOUT_MS = 10_000
CONFIRMATION = re.compile(
    r"(application (has been |was )?(successfully )?(received|submitted)|thank(s| you) for (applying|your application))", re.I
)
REFERENCE = re.compile(r"(?:reference|confirmation)(?: number| id| code)?\s*[:#]\s*([A-Z0-9][A-Z0-9-]{3,})", re.I)


@dataclass
class Plan:
    url: str
    fields: dict  # full_name, first_name, last_name, email, phone, linkedin, github, portfolio, city, country
    resume_path: str
    cover_letter_path: str
    cover_letter_text: str
    known_answers: list  # [{question, answer}]
    dry_run: bool = True


@dataclass
class Outcome:
    status: str  # confirmed / uncertain / failed / review / dry_run
    reason: str = ""
    reference: str = ""
    confirmation_text: str = ""
    screenshot: bytes | None = None
    unanswered: list = field(default_factory=list)
    log: list = field(default_factory=list)
    clicked: bool = False


def host_allowed(url: str) -> bool:
    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username:
        return False
    netloc = parsed.netloc.lower()
    return netloc in settings.AUTOMATION_ALLOWED_HOSTS or (port is None and parsed.hostname in settings.AUTOMATION_ALLOWED_HOSTS)


def _off_loop(function, *args):
    def run():
        try:
            return function(*args)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(run).result()


FIELD_PATTERNS = [
    ("first_name", r"first name|given name"),
    ("last_name", r"last name|surname|family name"),
    ("full_name", r"^(full |your )?name\b"),
    ("email", r"e-?mail"),
    ("phone", r"phone|mobile|telephone"),
    ("linkedin", r"linkedin"),
    ("github", r"github"),
    ("portfolio", r"portfolio|website"),
    ("city", r"^city\b|current city"),
    ("country", r"^country\b"),
]

_COLLECT = """() => {
  const visible = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const out = []; const radios = {};
  document.querySelectorAll('input, textarea, select').forEach((e, i) => {
    if (['hidden','submit','button'].includes(e.type) || !visible(e) || e.disabled) return;
    e.setAttribute('data-cp', i);
    const labelText = l => { const c = l.cloneNode(true); c.querySelectorAll('select, textarea, input').forEach(n => n.remove()); return c.textContent.replace(/\\s+/g, ' '); };
    const own = (e.labels && e.labels.length ? labelText(e.labels[0]) : '') || e.getAttribute('aria-label') || e.placeholder || e.name || '';
    const group = e.closest('fieldset'); const legend = group && group.querySelector('legend');
    const item = {id: i, type: e.tagName === 'SELECT' ? 'select' : (e.type || 'text'), label: own.replace(/\\*/g,'').trim(),
      required: e.required || e.getAttribute('aria-required') === 'true',
      filled: (e.type === 'checkbox' || e.type === 'radio') ? e.checked : !!e.value,
      options: e.tagName === 'SELECT' ? [...e.options].filter(o => o.value).map(o => o.text.trim()) : []};
    if (e.type === 'radio') {
      const key = e.name;
      if (!radios[key]) { radios[key] = {id: i, type: 'radio', label: (legend ? legend.innerText : e.name).replace(/\\*/g,'').trim(), required: false, filled: false, options: [], ids: []}; out.push(radios[key]); }
      radios[key].options.push(item.label); radios[key].ids.push(i);
      radios[key].required = radios[key].required || item.required; radios[key].filled = radios[key].filled || e.checked;
      return;
    }
    out.push(item);
  });
  return out;
}"""


def _interruption(page) -> str:
    if page.locator(".g-recaptcha, .h-captcha, [data-sitekey], iframe[src*='captcha'], [id*='captcha' i], [class*='captcha' i]").count():
        return "CAPTCHA present: complete this application yourself"
    if page.locator("input[autocomplete='one-time-code'], input[name*='otp' i], input[name*='mfa' i]").count():
        return "Multi-factor authentication required"
    if page.locator("input[type='password']:visible").count():
        return "The site requires signing in"
    return ""


def _value_for(label: str, plan: Plan) -> str | None:
    for key, pattern in FIELD_PATTERNS:
        if re.search(pattern, label, re.I):
            return plan.fields.get(key) or None
    return None


def _option(options: list[str], answer: str) -> str | None:
    return next((o for o in options if o.lower() == answer.strip().lower()), None)


_FILE_PART = re.compile(rb'filename="([^"\r\n]*)"\r\n(?:[^\r\n]+\r\n)*\r\n')


def restore_files(body: bytes, uploads: dict[str, bytes]) -> bytes | None:
    """Chromium omits file contents from intercepted bodies; put back the ones we attached.

    Returns None if a named file part cannot be reproduced, so nothing partial is sent.
    """
    pieces, last = [], 0
    for match in _FILE_PART.finditer(body):
        name = match[1].decode("utf-8", "replace")
        if not name or not body.startswith(b"\r\n--", match.end()):
            continue  # no file chosen, or the content is already present
        if name not in uploads:
            return None
        pieces += [body[last : match.end()], uploads[name]]
        last = match.end()
    return b"".join(pieces) + body[last:]


class GenericFormAdapter:
    name = "generic_form"

    def __init__(self, answer_question, before_submit):
        """answer_question(label) -> str; before_submit() -> list of blocking reasons. Both may use the DB."""
        self.answer_question = answer_question
        self.before_submit = before_submit

    def run(self, plan: Plan) -> Outcome:
        if not host_allowed(plan.url):
            return Outcome("review", "This site is not authorised for automation; apply manually")
        outcome = Outcome("failed")
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=settings.CHROMIUM_EXECUTABLE or None)
                context = browser.new_context(service_workers="block")
                self._guard_network(context, plan, outcome)
                page = context.new_page()
                page.set_default_timeout(TIMEOUT_MS)
                try:
                    self._drive(page, plan, outcome)
                except PlaywrightError as exc:
                    message = str(exc).splitlines()[0][:200]
                    if outcome.clicked:
                        outcome.status, outcome.reason = "uncertain", f"Error after submitting: {message}"
                    else:
                        outcome.status, outcome.reason = "failed", f"Browser error before submitting: {message}"
                finally:
                    context.close()
                    browser.close()
        except PlaywrightError as exc:
            outcome.status = "uncertain" if outcome.clicked else "failed"
            outcome.reason = outcome.reason or str(exc).splitlines()[0][:200]
        return outcome

    def _guard_network(self, context, plan: Plan, out: Outcome):
        """Every request is sent by us, once, and only to allow-listed hosts.

        Chromium silently resends a POST when the connection drops before a reply,
        which would file an application twice. Fetching with no retries prevents
        that, and lets each redirect target be checked before it is followed.
        """
        sent = {"final": False}
        uploads = {Path(p).name: Path(p).read_bytes() for p in (plan.resume_path, plan.cover_letter_path) if p}

        def guard(route):
            request = route.request
            if not host_allowed(request.url):
                return route.abort()
            if request.method == "POST" and out.clicked:
                if sent["final"]:
                    return route.abort()
                sent["final"] = True
            body = request.post_data_buffer
            if body is not None and "multipart/form-data" in request.headers.get("content-type", ""):
                body = restore_files(body, uploads)
                if body is None:
                    out.log.append("blocked a request whose attachment could not be reproduced")
                    return route.abort()
            try:
                response = route.fetch(post_data=body, max_redirects=0, max_retries=0, timeout=TIMEOUT_MS)
            except PlaywrightError:
                return route.abort("connectionfailed")
            location = response.headers.get("location")
            if 300 <= response.status < 400 and location and not host_allowed(urljoin(request.url, location)):
                return route.abort()
            return route.fulfill(response=response)

        context.route("**/*", guard)
        context.route_web_socket("**/*", lambda socket: socket.close())

    def _drive(self, page, plan: Plan, out: Outcome):
        response = page.goto(plan.url)
        if response and response.status >= 400:
            out.reason = f"Application page returned HTTP {response.status}"
            return
        for step in range(1, 11):
            if reason := _interruption(page):
                out.status, out.reason = "review", reason
                out.screenshot = self._screenshot(page)
                return
            for _ in range(4):  # answering may reveal further fields
                if not self._fill(page, plan, out):
                    break
            missing = [f["label"] for f in page.evaluate(_COLLECT) if f["required"] and not f["filled"]]
            if missing:
                out.status, out.reason, out.unanswered = "review", "Required questions need your answer", missing
                out.screenshot = self._screenshot(page)
                return
            advance = page.locator("button:visible, input[type=submit]:visible").filter(has_text=re.compile(r"^\s*(next|continue)\b", re.I))
            if advance.count():
                out.log.append(f"step {step} completed")
                before = page.content()
                advance.first.click()
                page.wait_for_load_state()
                if page.content() == before:
                    out.status, out.reason = "failed", "The form did not advance; check for validation errors"
                    return
                continue
            submit = page.locator("button[type=submit]:visible, input[type=submit]:visible, button:visible:has-text('Submit')")
            if submit.count() != 1:
                out.status, out.reason = "review", "Could not identify a single submit button"
                return
            self._submit(page, submit.first, plan, out)
            return
        out.status, out.reason = "review", "The form has too many steps"

    def _fill(self, page, plan: Plan, out: Outcome) -> bool:
        changed = False
        for item in page.evaluate(_COLLECT):
            if item["filled"]:
                continue
            label, kind = item["label"], item["type"]
            locator = page.locator(f"[data-cp='{item['id']}']")
            if kind == "file":
                if re.search(r"cover", label, re.I):
                    path = plan.cover_letter_path
                elif re.search(r"resume|cv\b|curriculum", label, re.I):
                    path = plan.resume_path
                else:
                    continue
                if path:
                    locator.set_input_files(path)
                    out.log.append(f"uploaded document for '{label}'")
                    changed = True
                continue
            if kind == "textarea" and re.search(r"cover letter", label, re.I):
                if plan.cover_letter_text:
                    locator.fill(plan.cover_letter_text)
                    changed = True
                continue
            value = _value_for(label, plan) if kind not in ("checkbox", "radio") else None
            if value is None:
                value = _off_loop(self.answer_question, label)
            if not value:
                continue
            if kind == "select":
                if option := _option(item["options"], value):
                    locator.select_option(label=option)
                else:
                    continue
            elif kind == "radio":
                if (option := _option(item["options"], value)) is None:
                    continue
                page.locator(f"[data-cp='{item['ids'][item['options'].index(option)]}']").check()
            elif kind == "checkbox":
                if value.strip().lower() != "yes":
                    continue
                locator.check()
            else:
                locator.fill(value)
            out.log.append(f"filled '{label}'")
            changed = True
        return changed

    def _submit(self, page, button, plan: Plan, out: Outcome):
        if plan.dry_run:
            out.status, out.reason = "dry_run", "Dry run: the form was completed but not submitted"
            out.screenshot = self._screenshot(page)
            return
        if blocks := _off_loop(self.before_submit):
            out.status, out.reason = "review", "; ".join(blocks)
            return
        out.clicked = True
        out.log.append("submit pressed")
        button.click()
        page.wait_for_load_state()
        try:
            page.get_by_text(CONFIRMATION).first.wait_for(timeout=TIMEOUT_MS)
        except PlaywrightError:
            errors = page.locator("[role=alert]:visible, .error:visible")
            out.screenshot = self._screenshot(page)
            if errors.count() and page.locator("form:visible").count():
                out.status, out.reason = "failed", f"The site rejected the form: {errors.first.inner_text()[:200]}"
            else:
                out.status, out.reason = "uncertain", "No confirmation was shown after submitting"
            return
        body = page.inner_text("body")
        out.status = "confirmed"
        out.confirmation_text = body[:1000]
        out.reference = match[1] if (match := REFERENCE.search(body)) else ""
        out.screenshot = self._screenshot(page)

    def _screenshot(self, page) -> bytes:
        """Mask everything typed into the form before capturing evidence."""
        return page.screenshot(mask=[page.locator("input, textarea, select")], full_page=True)


CAPABILITIES = [
    # platform, discovery, details, form preparation, submission, confirmation, notes
    ("Greenhouse, Lever, Ashby", "yes", "yes", "assisted", "by you", "you record it", "Submission APIs need the employer's key."),
    ("Remotive, Remote OK, We Work Remotely", "yes", "yes", "assisted", "by you", "you record it", "No applicant submission API."),
    ("Job Bank (Canada)", "yes", "yes", "assisted", "by you", "you record it", "Follow the posting's instructions."),
    ("Jamaican government (OSC)", "yes", "yes", "assisted", "by you (email)", "you record it", "Unsent email draft provided."),
    ("Employer careers pages, feeds, URL, paste", "yes", "varies", "assisted", "by you", "you record it", "Only public data is read."),
    ("Generic HTML form", "n/a", "n/a", "yes", "allow-listed hosts only", "yes", "Tested against local mock sites only."),
    (
        "LinkedIn, Indeed, Glassdoor, Workday, iCIMS, Taleo, SuccessFactors",
        "no",
        "no",
        "assisted",
        "by you",
        "you record it",
        "Automation is restricted or unverified.",
    ),
]
