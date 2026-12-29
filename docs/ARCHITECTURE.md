# Architecture

A modular Django monolith. Web pages and the REST API call the same service functions, so safeguards apply to both.

```mermaid
flowchart LR
  U[Browser / API client] --> N[nginx] --> W[web: Django + gunicorn]
  W --> P[(PostgreSQL + pgvector)]
  W --> F[(private file volume)]
  W --> R[(Redis)]
  S[scheduler: Celery beat] --> R
  R --> WK[worker]
  R --> SW[submission-worker: Chromium, concurrency 1]
  WK --> P
  SW --> P
  WK --> M[SMTP]
  WK --> J[public job APIs]
  SW --> E[allow-listed application sites only]
```

| Module | Responsibility |
|---|---|
| `core` | audit events, redacting logs, security headers, private storage, SSRF-safe fetch, health and metrics |
| `accounts` | users, workspaces, roles, MFA |
| `candidates` | master profile, provenance, consent, preferences, export and deletion |
| `documents` | upload validation, text extraction and OCR, parsing, review and merge |
| `resumes` | structured resume schema, templates, rendering, versions |
| `ai_engine` | provider-independent gateway |
| `ats_engine` | job analysis, scoring, layout checks, integrity, optimisation |
| `jobs` | sources, ingestion, de-duplication, risk, eligibility, matching |
| `applications` | policy, state machine, screening answers, cover letters, submission |
| `notifications` | transactional outbox, recruiter messages |
| `analytics` | metrics, exports, skill gaps, interview preparation |

## Key flows
**Truthfulness.** Uploaded text is parsed into an extraction; nothing reaches the profile until the user approves it.
Builders read only `VERIFIED` / `USER_CONFIRMED` facts. Every optimiser or AI proposal is re-checked against them.

**Submission.** `prepare` builds the package and either queues it or asks for review. The submission task claims a
`QUEUED` application, fills the form, re-checks every hard block immediately before pressing submit, and records
confirmed, failed or uncertain. Tasks are acknowledged early and never retried.

**Notifications.** Events are written to an outbox with a dedupe key and delivered by a periodic task with back-off.
