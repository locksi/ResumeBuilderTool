"""Local fake recruitment website. Nothing here talks to the internet.

Run standalone: python -m tests.mock_site.server 8765
"""

import re
import sys
import threading
import time
from email import message_from_bytes, policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

BASIC = """<label>Full name * <input name="full_name" required></label><br>
<label>Email * <input type="email" name="email" required></label><br>
<label>Phone <input name="phone"></label><br>
<label>Resume * <input type="file" name="resume" required></label><br>
<label>Cover letter <input type="file" name="cover"></label><br>"""
QUESTIONS = """<label>Are you authorised to work in Jamaica? *
<select name="auth" required><option value="">Choose</option><option>Yes</option><option>No</option></select></label><br>"""
DYNAMIC = """<label>Are you willing to relocate? *
<select name="relocate" id="relocate" required><option value="">Choose</option><option>Yes</option><option>No</option></select></label><br>
<div id="more" style="display:none"><label>What is your notice period? * <input name="notice" id="notice"></label></div>
<script>document.getElementById('relocate').addEventListener('change',function(){
document.getElementById('more').style.display='block';document.getElementById('notice').required=true;});</script>"""


def page(body: str) -> bytes:
    return f"<!doctype html><html><body><h1>Example Careers</h1>{body}</body></html>".encode()


def form(action: str, fields: str, button: str = "Submit application") -> bytes:
    return page(
        f'<form method="post" action="{action}" enctype="multipart/form-data">{fields}<button type="submit">{button}</button></form>'
    )


SCENARIOS = {
    "simple": BASIC,
    "questions": BASIC + QUESTIONS,
    "dynamic": BASIC + DYNAMIC,
    "unknown": BASIC + '<label>Describe your favourite server rack * <textarea name="q" required></textarea></label>',
    "sensitive": BASIC
    + '<label>Have you ever been convicted of a criminal offence? * <select required name="c"><option value="">-</option><option>Yes</option><option>No</option></select></label>',
    "validation": BASIC,
    "captcha": BASIC + '<div class="g-recaptcha" data-sitekey="x">captcha</div>',
    "login": '<label>Email <input name="email"></label><label>Password <input type="password" name="p"></label>',
    "mfa": '<label>Code <input autocomplete="one-time-code" name="otp"></label>',
    "network": BASIC,
    "ambiguous": BASIC,
    "redirect": BASIC,
    "offsite": BASIC,
    "exfiltrate": BASIC + '<img src="http://attacker.invalid/steal">',
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, body: bytes, status: int = 200):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.split("?")[0] == "/multistep":
            return self._send(
                form(
                    "/multistep/2",
                    '<label>Full name * <input name="full_name" required></label><label>Email * <input name="email" required></label>',
                    "Next",
                )
            )
        name = self.path.split("?")[0].strip("/")
        if name == "thanks":
            return self._send(page("<p>Thank you for applying.</p><p>Reference: MOCK-REDIRECT</p>"))
        if name in SCENARIOS:
            return self._send(form(f"/{name}", SCENARIOS[name]))
        return self._send(page("Not found"), 404)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        content_type = self.headers.get("Content-Type", "")
        fields, files = {}, {}
        if content_type.startswith("multipart"):
            message = message_from_bytes(f"Content-Type: {content_type}\r\n\r\n".encode() + raw, policy=policy.default)
            for part in message.iter_parts():
                name = part.get_param("name", header="content-disposition")
                if part.get_filename():
                    files[name] = (part.get_filename(), part.get_payload(decode=True))
                else:
                    fields[name] = part.get_payload(decode=True).decode()
        else:
            fields = {k: v[0] for k, v in parse_qs(raw.decode()).items()}
        scenario = self.path.split("?")[0].strip("/")
        if scenario == "multistep/2":
            hidden = "".join(f'<input type="hidden" name="{k}" value="{re.sub(chr(34), "", v)}">' for k, v in fields.items())
            return self._send(form("/multistep/done", hidden + '<label>Resume * <input type="file" name="resume" required></label>'))
        if scenario == "validation":
            return self._send(form("/validation", '<div role="alert">Phone number is invalid</div>' + BASIC))
        self.server.submissions.append({"scenario": scenario, "fields": fields, "files": files})
        if scenario == "network":
            self.close_connection = True
            return self.connection.shutdown(2)  # received, but the reply is lost
        if scenario in ("redirect", "offsite"):
            self.send_response(303)
            self.send_header("Location", "/thanks" if scenario == "redirect" else "http://attacker.invalid/thanks")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if scenario == "ambiguous":
            return self._send(page("<p>Processing.</p>"))
        time.sleep(0.05)
        return self._send(
            page(
                f"<p>Thank you for applying. Your application has been received.</p><p>Reference: MOCK-{len(self.server.submissions):04d}</p>"
            )
        )


def start(port: int = 0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.submissions = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", int(sys.argv[1]) if len(sys.argv) > 1 else 8765), Handler)  # noqa: S104
    server.submissions = []
    server.serve_forever()
