# Threat model

Assets: resumes and personal data, account credentials, the ability to act in a candidate's name.

| Threat | Mitigation | Residual risk |
|---|---|---|
| Cross-tenant access | single scoping rule; tests on pages, files and API | a new view that bypasses the helper |
| Account takeover | Argon2, rate limits, optional TOTP | MFA optional; no recovery codes; password reset does not require MFA to set a new password (sign-in still does) |
| XSS | autoescaping, CSP without inline script | admin and docs pages rely on framework defaults |
| Malicious upload | signature, size and zip checks, no macros, optional ClamAV | parser vulnerabilities; no sandbox around parsing or OCR |
| SSRF | address checks on every hop, ports 80/443 | DNS rebinding between check and connect |
| Hostile application page | host allow-list on every request and redirect, service workers blocked, WebSockets closed, screenshots mask inputs | the allowed site receives the candidate's data by design |
| Prompt injection from job ads or resumes | delimited input, schema-validated output, integrity check, AI has no tools | plausible but unflattering wording |
| Duplicate or false application | unique constraint, row locks, early-ack tasks, uncertain state | a confirmation-like page that did not record the application |
| Fabricated claims | integrity check on optimiser, AI and editor | claims the term and number matching does not recognise |
| Secrets in logs or Git | redaction, `.gitignore`, gitleaks in CI | free-text personal data such as names can appear in logs |
| Stolen backup or disk | documented encryption requirement | database fields other than MFA secrets are not encrypted by the app |
