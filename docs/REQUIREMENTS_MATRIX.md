# Requirements matrix

Audit of [SPECIFICATION.md](SPECIFICATION.md) (the original master prompt, copied verbatim) against the source.
Section numbers (§) are the specification's. Audit started 2027-01-01 at commit `8629c3c`, by reading the code;
the same author wrote that code, so this is a self-audit, not an independent review.

## Status words

| Code | Meaning (§39) |
|---|---|
| **VLE** | VERIFIED_IN_LOCAL_ENVIRONMENT: exercised for real here (tests against real PostgreSQL, Chromium, files) |
| **TWM** | TESTED_WITH_MOCKS: the external party was a mock or local stand-in |
| **IU** | IMPLEMENTED_UNTESTED: code exists, no test shows it |
| **PART** | IN_PROGRESS: some of the requirement is missing (the remaining-work column says what) |
| **NS** | NOT_STARTED |
| **BLOCKED** | needs a credential, account or permission that is not available |
| **DEF** | DEFERRED |

Nothing is VERIFIED_WITH_AUTHORIZED_EXTERNAL_SERVICE. The only external services ever reached are the four
public job-board APIs (`-m live` tests).

Test files are abbreviated: `apps` = `tests/test_applications.py`, `ats` = `test_ats.py`, `docs` =
`test_documents_resumes.py`, `iso` = `test_isolation.py`, `jobs` = `test_jobs.py`, `svc` = `test_services.py`,
`web` = `test_web_api.py`, `celery` = `test_celery_redis.py`, `browser` = `test_browser.py`, `discovery`, `assisted`,
`mailbox`, `concurrency`, `acceptance` = `test_<name>.py`, `ops` = `test_operations.py`, `ats_eval` =
`test_ats_evaluation.py`.

Rows were first filled in by the M11 audit, brought up to date at M19 and again at M29 (2027-01-02).
Totals include the Phase 3 additions table.

## Totals

| VLE | PART | DEF | NS | TWM | BLOCKED | IU |
|---|---|---|---|---|---|---|
| 101 | 45 | 3 | 3 | 16 | 2 | 1 |

## Defects found by this audit

These are places where the product behaves differently from what its interface or documents say.

| ID | Defect | Where | Fix in |
|---|---|---|---|
| A1 | "Automatic" mode behaves exactly like "Hybrid", and neither processes matched vacancies by itself: an application is only prepared when a person (or API client) asks. | `applications/policy.py`, `jobs/tasks.py` | fixed in M15 |
| A2 | `discovery_interval_hours` is shown on the candidate preferences form and is read by nothing. | `candidates/models.py` | fixed in M14 |
| A3 | Deadlines written as "15 March 2027" are extracted but never enforced: eligibility and expiry only compare ISO dates. | `ats_engine/job_analysis.py`, `jobs/eligibility.py`, `jobs/ingest.py` | fixed in M14 |
| A4 | Submission limits are counted without a lock, so two workers submitting different jobs of one candidate at once can both pass a limit. Not yet reproduced. | `applications/engine.py`, `policy.py` | fixed in M18 |
| A5 | No custom 403/404/500 pages; no resource limits in Compose although §33 asks for them. | `templates/`, `compose.yaml` | fixed in M18 |
| A6 | `docs/ROADMAP.md` (§4) was never created, and `DEPLOYMENT.md` has no per-distribution instructions (§33). | `docs/` | fixed in M19 |
| A7 | Provider `healthy()` checks exist but nothing calls them; no screen or endpoint shows provider health. | `ai_engine/providers.py` | fixed in M12 |
| A8 | A user's edits to a cover letter or tailored resume never reach the application: "Prepare again" generates both afresh, although the letter page says preparing again will attach the edit. | `applications/engine.py::prepare`, `web/views_jobs.py::letter_detail` | fixed in M15 |

## §3–§6 Engineering rules, repository, stack, architecture

| Req | Implementation | Verification | Status | Remaining |
|---|---|---|---|---|
| No fabricated candidate facts | `ats_engine/integrity.py`, `resumes/changes.py` | `ats`, `docs`, `apps`, `test_claims.py`, `test_acceptance_scenarios.py` (G) | VLE | Unsupported-claim recall 0.945, target 0.95 |
| No hard-coded or committed secrets | `config/settings.py` env only; `.env.example` | gitleaks in CI | VLE | |
| Pinned, reproducible build | `pyproject.toml`, `uv.lock`, `docker/Dockerfile` | CI, image build | VLE | |
| Comprehensive audit log | `core/audit.py`, `AuditEvent` | `web`, `apps`, `test_members.py`, `test_account_security.py` | VLE | Page views of documents in the interface are not recorded; downloads are |
| §4 documents | `docs/`, root | read | VLE | |
| §5 Django, DRF, Postgres, pgvector, Celery, Redis, templates, HTMX, Tailwind, Chart.js | as listed | test suite | VLE | |
| §5 Alpine.js "where necessary" | not used (CSP forbids eval) | DECISIONS | DEF | |
| §5 accessible icon library | text and Unicode only | read | NS | Text and Unicode only |
| §5 PyMuPDF | replaced by pdfplumber + pypdfium2 (licence) | DECISIONS | VLE | |
| §6 modular apps | `apps/*` (consolidated) | read | VLE | |

## §7 Users and candidates

| Req | Implementation | Verification | Status | Remaining |
|---|---|---|---|---|
| Registration, login, password reset | `web/views_accounts.py` | `web`, `svc` | VLE | Delivery to a real inbox BLOCKED |
| Email verification | signed link | `web::test_register_and_verify` | PART | Not required for anything |
| Optional MFA (TOTP) | `accounts/services.py`, `accounts/security.py` | `web`, `svc`, `test_account_security.py` | VLE |  |
| Role-based access | `Membership.Role`, `Candidate.objects.for_user` | `iso` | VLE | |
| Workspace/member management UI | `accounts/members.py`, `web/views_accounts.py` | `test_members.py`, `browser` | VLE | No invitation for people without an account |
| Candidate-level permissions | `CandidateAccess`, candidate page | `iso`, `browser` | VLE | |
| Consent records | `CandidateConsent` | `web`, `svc`, `ats` | VLE | |
| Account settings, timezone, notification preferences | `/settings/`, `TimezoneMiddleware` | `svc` | VLE | Preferences are per user, not per candidate |
| Multiple candidates per account | yes | `iso`, `web` | VLE | |
| Candidate export and deletion | `candidates/services.py` (JSON and ZIP) | `svc`, `ops`, `browser` | VLE | |
| Account deletion and account data export | `accounts/security.py` | `test_account_security.py` | VLE | Backups are not rewritten |
| Session management (list/revoke) | `accounts/security.py`, `core/middleware.py` | `test_account_security.py` | VLE |  |
| Tenant isolation tests | `iso` | `iso`, `test_tenant_isolation.py` | VLE | The sweep covers web routes |

## §8–§10 Profile, import, resume builder

| Req | Implementation | Verification | Status | Remaining |
|---|---|---|---|---|
| Profile fields (personal, professional, education, preferences) | `candidates/models.py`, forms | `svc`, `docs` | VLE | Industry/leadership experience have no dedicated fields |
| Provenance and verification statuses | `Provenance` base class | `docs` | VLE | CONFLICTING/EXPIRED are set by hand only |
| PDF, DOCX, TXT, MD, PNG, JPEG, scanned PDF | `documents/files.py` | `docs` (incl. OCR) | VLE | Markdown tables untested |
| Type, extension, size, malware hook | `validate_upload`, `scan_for_malware` | `docs` | VLE | ClamAV path is IU |
| Extraction of sections, contact, jobs, education, certs, skills, dates, confidence | `documents/parsing.py` | `docs`, `ats_eval` | VLE | English layouts; measured in ATS_EVALUATION.md, developer-authored set |
| Duplicate and conflict detection | sha256, `find_conflicts` | `docs`, `svc` | VLE | Conflicts limited; overlapping dates not flagged (M13) |
| Review, correct, side-by-side, merge | `review_document.html` | `web`, `docs` | VLE | |
| Create from scratch / document / profile | `resume_create` | `web` | VLE | |
| Section edit, reorder, custom, autosave | `resume_edit.html`, HTMX | `web` | VLE | Autosave in a real browser is not tested (M17) |
| Versions, compare, restore, preview | `resumes/services.py` | `docs`, `web` | VLE | |
| Undo/redo | versions only | none | PART | "where practical"; DEF |
| AI rewriting in the editor, grammar correction, summary generation | AI rewrite and summary buttons in the editor | tests/test_ai.py, real-model run | PART | Grammar-only correction not separate |
| Regional conventions | page size by country | `docs` | PART | |
| Length 1/2/3/auto | `fit_to_pages` | `docs` | VLE | |
| Font, size, margins, spacing, accent, page size, section order | `templates_catalog.py` | `docs` | VLE | |
| Heading styles selectable | fixed per template | none | PART | |
| Eight templates, single column | `TEMPLATES` | `docs::test_every_template_exports_extractable_text` | VLE | No decorative templates, so nothing to label |
| PDF, DOCX, TXT, JSON, Markdown export, validated | `render.py`, `validate_export` | `docs` | VLE | |

## §11 ATS engine

| Req | Implementation | Verification | Status | Remaining |
|---|---|---|---|---|
| Job fields: title, seniority, skills, education, certs, years, responsibilities, location, authorisation, sponsorship, type, salary, clearance, questions, deadline | `job_analysis.py` | `ats`, corpus, [benchmark](EXTERNAL_ATS_BENCHMARK.md) | PART | Preferred education and industry not separated |
| Mandatory/preferred/desirable/unclear with evidence | same | `ats` | VLE | |
| Exact, phrase, acronym, synonym, taxonomy matching | `taxonomy.py` | `ats` | VLE | Taxonomy is small and IT/admin-leaning (M13) |
| Semantic and context-aware matching | `similarity.py`, `jobs/ranking.py`, `ats_engine/nlp/` | `ats`, `test_ranking.py`, ranking evaluation | PART | Embeddings order recommended jobs; the ATS estimate is lexical |
| Placement, duplicate, stuffing analysis | `scoring.stuffing` | `ats` | PART | No placement analysis |
| Format checks: extraction, order, headings, columns, tables, text boxes, images, headers, hidden text, clipping, corruption, size, length | `document_checks.py` | `ats`, `docs` | PART | Fonts, hyperlinks, bullets not checked |
| AI screening compatibility | semantic, experience, education categories; readability | `ats` | PART | Seniority, industry, consistency not scored |
| No hidden text or stuffing in output | renderer; integrity | `ats` | VLE | |
| Separate scores; 20/25/10/20/15/10 | `scoring.py` | `ats` | PART | Weights are versioned in code, not configurable at run time |
| Eligibility separate; blocking issues listed; labelled estimate | yes | `ats`, `web` | VLE | |
| Bounded optimisation loop, integrity gate | `optimizer.py` | `ats` | VLE | No cost bound beyond gateway budgets |
| Before/after report | ATS page, `Application.report` | `web` | PART | Per-category comparison shown; not downloadable |
| Corpus ≥30/≥30 with labels and measures | `fixtures/ats_eval`, `scripts/evaluate_ats.py` | `ats_eval` | VLE | 110 resumes and 110 vacancies, developer-authored; third-party labels cover skill spans only |

## §12 AI providers

| Req | Implementation | Verification | Status | Remaining |
|---|---|---|---|---|
| Anthropic, OpenAI, Gemini, compatible | `ai_engine/providers.py` | fake HTTP (`test_services`, `test_ai`) | TWM | Live calls BLOCKED (no keys) |
| Ollama | native API adapter | `test_ai` live test, `scripts/evaluate_ai.py` | VLE | One 1.5B model on CPU measured |
| Local embedding models | `ats_engine/nlp/` (ONNX MiniLM), Ollama | ranking evaluation, `test_ai` live | VLE |  |
| Mock provider | `MockProvider` | whole suite | VLE | |
| Per-task provider/model configuration, switching | Settings → AI Providers; `TaskRoute` | `test_ai` | VLE |  |
| Structured output, schema validation, retry, timeout, fallback | `gateway.py` | `ats` | TWM | |
| Rate limiting | per-provider requests per minute | `test_ai` | VLE |  |
| Token and cost accounting, daily/monthly limits | `AIRequest`, global and per-candidate budgets, usage table | `test_ai`, `test_ats` | TWM | Prices for unpriced models are over-estimates; no paid call made |
| Caching, prompt versioning | `gateway.py` | `test_members.py::test_an_identical_request_is_answered_from_the_cache` | VLE |  |
| Health checks | connection test button with model discovery | `test_ai`, live run | VLE | No scheduled health check (M18) |
| Consent, redaction | gateway | `ats` | PART | Redacts email and phone only; not configurable |
| AI used per task (extraction, job analysis, screening, interview prep) | rewrite, summary, cover letter, interview questions, embeddings | `test_ai`, real-model run | PART | Extraction and job analysis stay deterministic; embeddings unused by matching (M13) |
| Injection cannot grant permissions | gateway has no tools; integrity gate | `ats` | VLE | |

## §13–§15, §30 Discovery, eligibility, matching, risk

| Req | Implementation | Verification | Status | Remaining |
|---|---|---|---|---|
| Greenhouse, Lever, Ashby, Remotive | `jobs/sources.py` | `jobs` fixtures + live | VLE |  |
| SmartRecruiters, Workable, Recruitee, Remote OK, We Work Remotely, Canada Job Bank, USAJOBS, EURES, CaribbeanJobs, Jamaican government, employer career sites | `jobs/feeds.py` (SmartRecruiters, Recruitee, Remote OK, WWR, Job Bank, Jamaican OSC, employer pages) | `discovery`, `acceptance`, live (SmartRecruiters, Recruitee) | PART | Workable, USAJOBS, EURES not built; CaribbeanJobs has no permitted feed |
| LinkedIn, Indeed, Glassdoor, ZipRecruiter, Wellfound | manual paste/URL only | `svc` | DEF | No permitted access |
| Manual and scheduled discovery, URL import, paste | tasks, views | `jobs`, `svc` | VLE | |
| RSS ingestion, pagination, source rate limits | `jobs/feeds.py` | `discovery` | VLE | |
| Incremental sync, change detection, versions | `ingest.py` | `jobs` | PART | Sources are refetched in full |
| Expiry detection | listing disappearance, age, deadlines, page re-check | `discovery` | VLE | |
| Source health | failure counter, error text | `jobs` | PART | Metric and alert rule exist; no alert delivery |
| Duplicates, canonical URL, cross-source | `ingest.upsert` | `jobs` | VLE | Fuzzy duplicates missed (M14) |
| Salary normalisation, currency conversion | `vacancy_facts.py`, `currency.py` | `discovery` | VLE | Read from wording; can be missed |
| Sponsorship classification | yes/no/unknown from text | `jobs` | VLE | |
| §14 eligibility checks and five statuses | `eligibility.py` | `jobs` | PART | Employment classification not checked |
| Remote is not worldwide | `remote_region` check | `jobs` | VLE | |
| §15 weights 30/25/15/15/10/5, explanation, actions | `matching.py` | `jobs`, `test_search.py` | PART | Weights and action thresholds not configurable |
| Gates before automatic submission | `policy.py` | `apps` | VLE | |
| §30 indicators and four levels | `risk.py` | `jobs` | PART | Impersonation, redirects, block-list configuration missing |

## §16–§18 Tailoring, cover letters, screening

| Req | Implementation | Verification | Status | Remaining |
|---|---|---|---|---|
| Per-vacancy resume, relevant reorder, no title/date changes | `optimizer.py`, `engine.prepare` | `ats`, `apps`, `web` | VLE | Irrelevant material is not removed |
| Retain profile, job, template, AI, prompt versions, analysis, time, checksum | `ResumeVersion`, `ATSAssessment` | `apps` | PART | No template version |
| Cover letters, six styles, motivation, edit, export PDF/DOCX/TXT | `cover_letters.py` | `svc`, `apps`, `assisted` | VLE | |
| Company information from authorised sources | none used | none | NS | DEF |
| Answer library with the listed fields | `ScreeningAnswer` | `apps`, `svc` | VLE | |
| Seven classifications, never guess sensitive/legal | `screening.py` | `apps` | VLE | |

## §19–§21 Application engine, adapters, state machine

| Req | Implementation | Verification | Status | Remaining |
|---|---|---|---|---|
| Manual mode | `policy.py` | `apps` | VLE |  |
| Hybrid and Automatic modes | `policy.py`, `engine.auto_prepare` | `assisted` | TWM | Auto-preparation is opt-in; submission only to allowed hosts |
| 18-step workflow | `engine.py` | `apps`, `web` | TWM | Vacancy is not re-fetched before submission |
| Daily/weekly/company limits, cooldown, thresholds, exclusions, duplicates | `policy.hard_blocks` | `apps` | VLE | A4 |
| Idempotency, locking, audit, kill switches (global, candidate, source), recheck before submit | `engine.submit`, `states.py` | `apps`, `concurrency`, `test_acceptance_scenarios.py` (J) | VLE | No `Idempotency-Key` header in the API; queue suspension is the global switch |
| No retry of ambiguous submission | `tasks.py`, `_guard_network`, reconciler | `apps` | VLE | |
| Common typed adapter interface with the listed methods | `routes.py`, `automation.py` | `assisted`, `apps` | PART | Routing plus one form adapter; no common interface with further implementations |
| Authorised API adapter | none | none | BLOCKED | Every platform reviewed needs an employer key |
| Generic HTML form adapter (Playwright) | `automation.py` | `apps` against mock sites | TWM | Allow-listed hosts only |
| Greenhouse/Lever/Ashby/etc. submission | none | none | BLOCKED | Employer-side API keys (M15 assisted workflow) |
| Email-based application adapter | `applications/email_application.py`, `email_instructions.py` | `test_email_applications.py`, acceptance scenario D | TWM | Local SMTP server only; never sent to an employer |
| Manual hand-off | `routes.py`, application page | `assisted`, `browser` | VLE | The person’s report is not independently verified |
| Capability matrix | `CAPABILITIES`, admin page | `iso` | VLE | Not the nine columns of §20 |
| Pause on CAPTCHA, MFA, login, unknown, unclear | `automation.py` | `apps` | TWM | |
| §21 states, validated transitions with history | `states.py` | `apps` | VLE | |

## §22–§23 Email, recruiter responses

| Req | Implementation | Verification | Status | Remaining |
|---|---|---|---|---|
| SMTP and development capture | Django mail, Mailpit | `apps`, `celery`, Compose smoke | TWM | Real delivery BLOCKED |
| Gmail API, Microsoft Graph, OAuth token storage/revocation | `notifications/mailbox.py` | `mailbox` | TWM | Live use BLOCKED (no OAuth clients) |
| IMAP monitoring | `notifications/mailbox.py` | `mailbox` (GreenMail) | VLE | Against a local server only |
| Success notification content and attachments/links | `notifications/service.py` | `apps` | TWM | |
| Review, failure, daily summary, recruiter notifications | same, tasks | `apps`, `svc` | TWM | |
| Weekly summary, eligibility concern, follow-up reminder, source failure, AI limit, security alert | `notifications/service.py`, `tasks.py` | `mailbox`, `test_members.py`, `test_followup.py` | PART | No notice for eligibility concerns |
| Outbox, dedupe, retry, delivery status | `NotificationOutbox` | `apps`, `celery` | VLE | |
| Eight classifications | `inbox.RULES` | `apps` | PART | Accuracy not measured on independent data |
| Association with confidence | company, title, reference, domain | `apps` | PART | Thread ids and timestamps unused |
| Review before ambiguous status change; no auto replies | yes | `apps` | VLE | |
| Draft replies and follow-ups | `applications/timeline.py` | `test_followup.py` | VLE | Follow-up drafts only; replies to a recruiter are written by the person |

## §24–§26 Interface, analytics, preparation

| Req | Implementation | Verification | Status | Remaining |
|---|---|---|---|---|
| Seventeen navigation items | `base.html` | `browser` | VLE | Resume Builder and Library share an entry |
| Responsive, light/dark | Tailwind, `app.js` | `browser` | VLE | Chromium only |
| Search, filter, sort, pagination | jobs, applications | `web` | PART | Search and sort only on jobs |
| Loading, empty, error states | templates, `app.js` | `browser` (error pages); loading indicator seen in code only | VLE | |
| Keyboard navigation, accessibility | labels, skip link | none | IU | No accessibility audit |
| Dashboard metrics from stored data, demo labelled | `metrics.dashboard` | `web` | PART | No automation-health or AI-spend chart |
| Breakdowns by source, country, title, candidate, company, template, match, ATS, month | `metrics.GROUPS` | `web` | PART | Industry and date missing |
| Rates with sample warnings and intervals, maturity window | `metrics.py` | `web` | VLE | |
| Response time, failure rate, AI cost per application | `applications/timeline.py`, `analytics/metrics.py` | `test_followup.py`, `web` | VLE |  |
| Date filter, CSV/XLSX | analytics view | `web` | VLE | |
| Outcome analysis of summaries, length, keyword bands | partial via groups | none | PART | Partial through analytics groups |
| Interview pack and skill gaps | `analytics/preparation.py` | `web` | PART | Effort and eligibility impact not estimated |

## §27–§29 Data, API, security

| Req | Implementation | Verification | Status | Remaining |
|---|---|---|---|---|
| Normalised schema, constraints, indexes, UUIDs, UTC, ERD | models, `DATABASE_SCHEMA.md` | suite | PART | No migration tests; some listed entities are JSON or absent |
| `/api/v1` candidates, facts, documents, resumes, exports, ATS, jobs, match, applications, approval, cancel, notifications, analytics | `api/views.py` | `web`, `svc` | PART | No discovery trigger or resume generation; facts read-only |
| OpenAPI, validation, pagination, throttling, object permissions, errors, request id | DRF | `web`, `iso` | PART | Filtering only `q` and `state` |
| API cannot bypass safeguards | same services | `svc`, `iso` | VLE | |
| Password hashing, CSRF, XSS, SQL injection, SSRF, cookies, CSP | settings, middleware, `core/net.py` | `web`, `jobs`, `svc` | VLE | DNS rebinding residual; cookie `Secure` off by default |
| HTTPS-ready | `compose.prod.yaml`, `tls.conf` | recorded run (M18) | VLE | Checked with a self-signed certificate |
| Auth rate limiting, download authorisation | `common.rate_limited`, queryset scoping | `web`, `iso` | VLE | |
| Credential encryption | MultiFernet, `rotate_encryption_key` | `web`, `test_account_security.py` | VLE | Falls back to a key derived from `SECRET_KEY` |
| Upload limits, redaction, audit | yes | `docs`, `web` | VLE | |
| Dependency and secret scanning | CI | CI | VLE | Pillow advisory open (M18) |
| Backup encryption, retention policies | `core/retention.py` | `ops` | PART | Retention built (off by default); backups are not encrypted |
| Threat model | `THREAT_MODEL.md` | read | VLE | Review after M16 |

## §31–§33 Tasks, observability, deployment

| Req | Implementation | Verification | Status | Remaining |
|---|---|---|---|---|
| Discovery, expiry, delivery, daily summary, reconciliation schedules | `CELERY_BEAT_SCHEDULE` | `svc`, `celery` | VLE |  |
| Retention, backup, DB maintenance, source health, mail monitoring schedules | `CELERY_BEAT_SCHEDULE` | `ops` | PART | Retention, mail and discovery schedules exist; backup and DB maintenance are not scheduled |
| Per-candidate and cron schedules | `jobs/tasks.py` | `discovery` | PART | Per-source intervals; no cron expressions |
| Retries, backoff, timeouts, locks, idempotency, separate submission queue | tasks, compose | `apps`, `svc`, `concurrency`, `ops` | PART | No dead-letter view |
| Structured logs, request ids, health, readiness | `core` | `web` | VLE | No task ids |
| Prometheus metrics, Grafana | `/metrics`, `alerts.yml` | `ops`, M18 run | PART | AI latency, durations and document failures missing; no Alertmanager |
| Worker, AI, source, email health checks | heartbeat, `/metrics` | `ops`, `test_ai` | PART | Worker heartbeat and failing-mailbox metrics; no on-screen source health check |
| Compose services, volumes, health checks, restart, non-root | `compose.yaml` | smoke test, CI build | VLE | Resource limits (A5) |
| Object storage (S3) | `core/storage.py` | `ops` | TWM | Tested with moto only |
| Backup/restore scripts | `scripts/` | run once by hand | VLE | Not automated in tests |
| Upgrade, rollback, distro, ARM64, hardware notes | brief | none | PART | Upgrade notes in DEPLOYMENT.md; not tried on a fresh distribution or ARM64 |

## §34–§42 Milestones, tests, workflow, demo

| Req | Implementation | Verification | Status | Remaining |
|---|---|---|---|---|
| Mock recruitment sites for all listed scenarios | `tests/mock_site` | `apps` | VLE |  |
| Unit, integration, end-to-end, security tests | `tests/` | suite | VLE | Security testing is the project’s own only |
| Failure injection: AI, job source, email, expiry, network, ambiguous | reconciler, requeue | `apps`, `ops`, M18 run | PART | Browser timeout not injected |
| Failure injection: database, Redis, worker restart, browser timeout | reconciler only | `apps` | PART | M18 |
| ≥85% coverage of core logic | CI gate | baseline below | VLE | |
| Commit prefixes | history | `git log` | VLE | |
| Milestone tags | none exist | `git tag` | NS | Needs a decision; tags are pushed refs |
| Demo candidates A/B/C, synthetic jobs | `core/demo.py` | `svc` | VLE | |
| Example policy YAML (§37) | model defaults match; no YAML file or loader | none | PART | No YAML loader; `require_verified_screening_answers` etc. are fixed in code |
| Performance and cost rules (§38) | filtering, caching, budgets | `ats` | PART | No embedding cache, batch or per-job budget |
| Milestone SaaS (M10) | plans/billing absent | none | DEF | No payments authorised |

## Phase 3 additions

Requirements added by the Phase 3 prompt, beyond the original specification.

| Req | Implementation | Verification | Status | Remaining |
|---|---|---|---|---|
| M20 hybrid extraction, external evaluation | `ats_engine/nlp/` | `test_ats.py`, `test_ats_evaluation.py`, [benchmark](EXTERNAL_ATS_BENCHMARK.md) | PART | GREEN recall 0.75 against 0.80; field accuracy met; claim recall 0.945 against 0.95 |
| M21 claim provenance and change approval | `resumes/changes.py` | `test_claims.py` | VLE | Cannot verify every kind of claim |
| M22 ranking | `jobs/ranking.py` | [evaluation](JOB_RANKING_EVALUATION.md) | VLE | Developer-authored set |
| M23 international search | `jobs/search.py` | `test_search.py` | VLE | Reads wording; exchange rates need a current table |
| M24 email applications | `applications/email_application.py` | `test_email_applications.py` | TWM | Live SMTP, Gmail and Graph not run |
| M25 browser extension | `extension/` | `test_extension.py` | TWM | Mock forms only; Firefox and the toolbar prompt untested |
| M26 local models | `ai_engine/` | `test_ai.py`, [benchmark](MODEL_BENCHMARK.md) | VLE | Two small models; neither usable for cover letters |
| M27 follow-up | `applications/timeline.py` | `test_followup.py` | VLE | Nothing is sent automatically |
| M28 account security | `accounts/security.py` | `test_account_security.py` | VLE | No independent review |
| M30 acceptance A-J | tests | `test_acceptance_scenarios.py`, `test_extension.py`, `test_concurrency.py` | TWM | External parties are local stand-ins |

## Baseline (before any Phase 2 code change)

Run on 2027-01-01 against commit `8629c3c`, PostgreSQL and Redis on localhost, Chromium installed.

| Check | Command | Result |
|---|---|---|
| Tests | `pytest --cov=apps` | 123 passed, 0 failed, 4 live tests skipped, 452 s |
| Live job-board tests | `CP_LIVE_TESTS=1 pytest -m live` | 4 passed |
| Line coverage of `apps/` | same run | 92% (4663 statements, 382 missed) |
| Lint, format, types | `ruff check`, `ruff format --check`, `mypy apps config` | clean |
| Dependency audit | `pip-audit` on the locked set | 1 advisory: Pillow 13.0.0, CVE-2026-137940 |

Coverage by area, lowest first: `ats_engine/document_checks` 67%, `documents/files` 79%,
`applications/automation` 80%, `resumes/views` and `ai_engine/providers` 83%, `applications/policy` 84%,
`ats_engine/integrity` 85%, `applications/screening` 87%, `jobs/eligibility` 89%. Line coverage shows what ran,
not that every rule is asserted.
