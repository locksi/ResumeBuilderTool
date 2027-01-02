# What works in the real world, and what does not yet

As of 2027-01-02. "Verified" means a test or recorded run in this repository shows it; none of it is an independent review.

## Verified locally
Real software on one machine (PostgreSQL, Redis, Chromium, files, local models).

- Resume import (PDF, DOCX, text, images), review, merge, and building from scratch; PDF and DOCX export.
- Skill extraction, ATS estimate, claim checks, change-by-change approval ([EXTERNAL_ATS_BENCHMARK.md](EXTERNAL_ATS_BENCHMARK.md)).
- Job matching, eligibility, saved searches, ranking ([JOB_RANKING_EVALUATION.md](JOB_RANKING_EVALUATION.md)).
- Local AI through Ollama with two small models ([MODEL_BENCHMARK.md](MODEL_BENCHMARK.md)).
- Duplicate, limit, kill-switch and concurrency protection.
- Accounts, roles, workspace members, MFA and recovery codes, sessions, export and deletion.
- Follow-up scheduling, reminders and drafts; timeline; reply times.

## Verified against a live external service
Read-only calls to public vacancy APIs: Greenhouse, Lever, Ashby, Remotive, SmartRecruiters, Recruitee
(`CP_LIVE_TESTS=1 uv run pytest -m live`). These show the format was readable on the day of the run; it can change.
**Nothing has ever been submitted or emailed to a real employer.**

## Verified only with a local stand-in or mock

| Feature | Stand-in |
|---|---|
| Web form submission | Mock recruitment site; only hosts on `AUTOMATION_ALLOWED_HOSTS` |
| Applications by email | SMTP server on localhost ([EMAIL_APPLICATIONS.md](EMAIL_APPLICATIONS.md)) |
| Browser extension | Two mock forms, loopback permission pre-granted ([BROWSER_EXTENSION.md](BROWSER_EXTENSION.md)) |
| Mailbox monitoring | Local IMAP server |
| Gmail and Microsoft Graph (reading and sending), OAuth | Faked HTTP |
| Anthropic, OpenAI, Gemini | Faked HTTP |
| S3 storage | `moto` |

## Needs credentials you supply
Your own SMTP account (and `EMAIL_ALLOW_REAL=1`), Google or Microsoft OAuth applications, hosted AI API keys (paid),
an S3 bucket, and a domain with a TLS certificate.

## Needs a platform's authorisation
Submitting through Greenhouse, Lever, Ashby and similar needs a key the employer holds. LinkedIn, Indeed, Glassdoor and
others offer no permitted access for this, so those vacancies are pasted in by hand and applied to by the person.
Automating any real site's form needs that site's permission.

## Blockers before production use with other people's data
1. No independent security review or penetration test ([SECURITY_REVIEW.md](SECURITY_REVIEW.md)).
2. Accuracy has not been measured on real applicants' documents; no third party has checked the hand-written set.
3. One open Pillow advisory with no fixed release.
4. No alert delivery, no dead-letter view, backups not encrypted by the scripts.
5. No public or cloud deployment has been done; no load test of submission or extraction under concurrency.
6. No accessibility audit; Chromium only.
