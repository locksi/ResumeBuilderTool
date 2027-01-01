# Testing

```bash
uv run pytest
```

Needs PostgreSQL (with pgvector, a user that may create databases) and Redis on localhost, Tesseract, and Chromium.

```bash
CP_LIVE_TESTS=1 uv run pytest -m live
```

The live tests read four public job APIs. They submit nothing and need no key.

| File | Covers |
|---|---|
| `test_isolation.py` | cross-tenant pages, downloads and API; viewer and limited roles |
| `test_documents_resumes.py` | parsing, upload rejection, OCR, review/merge, all templates and formats, versions |
| `test_ats.py` | job analysis, scoring, integrity, optimiser, layout defects, AI gateway, benchmark floors |
| `test_jobs.py` | source parsers, SSRF, sync, eligibility cases, matching, scam flags, live APIs |
| `test_applications.py` | state machine, policies, kill switches, outbox, recruiter mail, browser runs against the mock site |
| `test_web_api.py`, `test_services.py` | workflow through the web, API, auth/MFA, tasks, provider adapters with fake transports |
| `test_celery_redis.py` | a real worker over a real Redis broker |

## Last local run (2027-01-01, M19)

| Check | Result |
|---|---|
| `pytest` | 197 passed, 5 skipped (live) |
| `pytest --cov=apps` | 91% line coverage |
| ruff check, ruff format, mypy, `makemigrations --check` | clean |
| pip-audit | one advisory, Pillow CVE-2026-137940, no fix available, unused code path |
| Docker stack smoke test, load, backup/restore, outages | see [PRODUCTION_READINESS.md](PRODUCTION_READINESS.md) |

Also covered since Phase 2: browser, end-to-end, concurrency, mailbox, discovery, operations and ATS evaluation tests.
The mailbox round trip is skipped unless GreenMail listens on 127.0.0.1:3143.

Not done: accessibility audit, cross-browser checks, independent security test.
