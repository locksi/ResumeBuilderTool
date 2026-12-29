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

## Last local run (2026-12-29)

| Check | Result |
|---|---|
| `pytest --cov=apps` | 123 passed, 4 skipped (live), 92% line coverage, 9.5 minutes |
| `pytest -m live` with `CP_LIVE_TESTS=1` | 4 passed |
| ruff check, ruff format, mypy | clean (mypy without django-stubs; a few line-level ignores) |
| `makemigrations --check` | no changes |
| pip-audit | one advisory, Pillow CVE-2026-137940, no fix available, unused code path |
| gitleaks over history | no leaks |
| Docker stack smoke test and backup/restore | passed (run by hand) |

Not done: load tests, accessibility audit, cross-browser checks, independent security test, failure injection for
database or Redis outages.
