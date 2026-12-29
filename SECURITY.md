# Security

## Reporting
Report vulnerabilities privately to the repository owner (GitHub security advisories). Do not open a public issue
containing exploit details or personal data.

## Controls in place
- Argon2 password hashing, TOTP MFA (secret encrypted at rest), rate limits on sign-in, registration, reset and token issue.
- The Django admin sign-in is redirected to the application sign-in, so it cannot skip MFA.
- One tenant-isolation rule for pages, downloads and API.
- CSRF protection; strict Content-Security-Policy without inline scripts; `X-Frame-Options`; `nosniff`.
- Uploads checked by content signature; macro-enabled and oversized files rejected; optional ClamAV hook.
- Private files outside the web root, served only by authorised views.
- SSRF protection on user-supplied URLs, re-checked at each redirect.
- Submission browser restricted to allow-listed hosts, including redirects and WebSockets.
- AI: explicit consent for external providers, contact details redacted, untrusted text delimited, output validated.
- CSV/XLSX export neutralises formulas. Logs redact e-mail addresses, phone numbers and secrets.

## Before production
TLS at the proxy with `SECURE_COOKIES=1`, unique `DJANGO_SECRET_KEY` and `FIELD_ENCRYPTION_KEY`, encrypted disks and
backups, and an independent security review. None has been performed. Residual risks: [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md).

## Dependency exception
CVE-2026-137940 (Pillow `ImageMath`) had no fixed release when last checked; this project does not call `ImageMath`.
