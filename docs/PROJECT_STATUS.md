# Project status

As of 2027-01-02. Branch `claude/stoic-franklin-n3e3uj`. No release tag yet.

## Phase 3: accuracy, applications and operations

M20 to M30 are implemented, with two accuracy targets missed and external integrations tested only against local
stand-ins. Results: [PHASE_3_FINAL_REPORT.md](PHASE_3_FINAL_REPORT.md). What runs for real:
[REAL_WORLD_CAPABILITIES.md](REAL_WORLD_CAPABILITIES.md).

## Phase 2: functional completion and independent validation

Per-requirement detail: [REQUIREMENTS_MATRIX.md](REQUIREMENTS_MATRIX.md). Original prompt:
[SPECIFICATION.md](SPECIFICATION.md).

| Milestone | Status |
|---|---|
| M11 Implementation audit and baseline | done: matrix written; baseline 123 passed, 4 live passed separately, 92% coverage |
| M12 Real AI integration | done for Ollama (real inference verified); Anthropic, OpenAI, Gemini tested with mocks only, no keys |
| M13 Independent ATS validation | done, with a limit: the 110/110 set is developer-authored; third-party labels cover skill spans only ([ATS_EVALUATION.md](ATS_EVALUATION.md)) |
| M14 Job discovery expansion | done except CaribbeanJobs (no permitted feed found) ([JOB_SOURCES.md](JOB_SOURCES.md)) |
| M15 Application integration readiness | done for assisted applications; no platform permits applicant API submission ([APPLICATION_INTEGRATIONS.md](APPLICATION_INTEGRATIONS.md)) |
| M16 Email integration | done; IMAP and SMTP verified against a local server, Gmail and Microsoft only with mocks (no OAuth clients) ([EMAIL.md](EMAIL.md)) |
| M17 Interface and browser acceptance | done in Chromium at three sizes; no other browsers, real devices or accessibility audit ([BROWSER_ACCEPTANCE.md](BROWSER_ACCEPTANCE.md)) |
| M18 Production readiness | done for a single-host trial; no independent security review, no real S3 or cloud ([PRODUCTION_READINESS.md](PRODUCTION_READINESS.md)) |
| M19 End-to-end acceptance | done against a local stand-in employer site; no real application sent ([FINAL_REPORT.md](FINAL_REPORT.md)) |

The audit found eight defects (A1–A8, listed in the matrix). All are fixed.

M12 testing also showed a real model turning "helped with resetting passwords" into "reset user passwords"; the
fact check now rejects that. Results: [AI_EVALUATION.md](AI_EVALUATION.md).

## Phase 1 milestones (as recorded before the audit)

The matrix shows that several of these rows overstated completeness; it takes precedence.

| Milestone | Status | Notes |
|---|---|---|
| 0 Planning and architecture | VERIFIED_IN_LOCAL_ENVIRONMENT | documents were written after the first implementation, not before |
| 1 Foundation | VERIFIED_IN_LOCAL_ENVIRONMENT | auth, MFA, roles, isolation, audit, health |
| 2 Profile and documents | VERIFIED_IN_LOCAL_ENVIRONMENT | no side-by-side original preview |
| 3 Resume builder | VERIFIED_IN_LOCAL_ENVIRONMENT | 8 templates; no undo/redo |
| 4 ATS engine | VERIFIED_IN_LOCAL_ENVIRONMENT | synthetic benchmark only |
| 5 Job discovery and matching | VERIFIED_IN_LOCAL_ENVIRONMENT | 4 public APIs tested live, read-only |
| 6 Application automation | TESTED_WITH_MOCKS | generic adapter; no real platform |
| 7 Notifications and responses | TESTED_WITH_MOCKS | SMTP to dev mailbox works; Gmail, Graph, IMAP NOT_STARTED |
| 8 Analytics and preparation | VERIFIED_IN_LOCAL_ENVIRONMENT | |
| 9 Production hardening | IN_PROGRESS | Docker, CI, backup done; no load test or security review; not deployed |
| 10 SaaS | DEFERRED | |

## Test results
See [TESTING.md](TESTING.md). Benchmark: [ATS_ENGINE.md](ATS_ENGINE.md).

GitHub Actions passed on `fdbedb8` (checks with coverage floor and dependency audit, secret scan, image build).

## Defects found by testing and fixed
- Chromium resent a POST after a dropped connection, so one click could file two applications.
- Re-issuing requests to fix that lost uploaded file bytes; restored and verified by hash.
- Redirects after page load were not checked against the automation allow-list.
- `<select>` labels included option text, so questions went unmatched.
- Identical advert text from two employers was merged as one job.
- Django admin sign-in bypassed MFA and rate limiting; password-reset mail skipped the real-mail gate.
- Negated skills counted as requirements; invented bullets under an unknown job escaped the integrity check.
- Docker: missing `libatomic1`, unreadable static files, nginx holding a stale upstream address.

## Open
- Pillow CVE-2026-137940 (no fix released; unused code).
- Test suite is slow (about 9.5 minutes).
- Limitations: [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## Needs from the owner
- An AI provider key, if AI wording should be verified live (costs money).
- Any recruitment site you are authorised to automate, before adding a platform adapter.
- Gmail or Microsoft OAuth app credentials, for mailbox monitoring.
- Hosting, domain and TLS choices before deployment.

## Next actions
1. Speed up the test suite.
2. Try real (your own) resumes through import and record parsing errors.
3. Mailbox monitoring over IMAP; MFA recovery codes; retention settings.
4. Independent security review before storing other people's data.

## Commits
| Hash | Subject |
|---|---|
| `9df33ea` | feat: project foundation, accounts, tenancy and security middleware |
| `2d0a00d` | feat: master profile, document import and resume builder |
| `525a686` | feat: AI gateway and ATS analysis engine |
| `9a47c10` | feat: job discovery, matching, application workflow and notifications |
| `d331cb9` | feat: web interface and REST API |
| `d62d865` | test: unit, integration and browser tests with a local mock recruitment site |
| `933ecbb` | fix: close admin MFA bypass, gate reset mail, apply page limit |
| `270865c` | test: web actions, API, background tasks, providers and a real Celery worker |
| `ba6bc5a` | test: synthetic ATS corpus and benchmark; fix: negated skills are not requirements |
| `ef3b077` | chore: lint and type-check clean; trust proxy client IP; readable static files |
| `8b875b5` | infra: Docker stack, monitoring, backup/restore, smoke test and CI |
