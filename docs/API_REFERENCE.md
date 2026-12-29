# API reference

Base path `/api/v1/`. Authenticate with `Authorization: Token <token>` or a signed-in session (with CSRF token).
The OpenAPI document at `/api/v1/schema/` is authoritative. There is no interactive docs UI.

| Method | Path | Notes |
|---|---|---|
| POST | `/token/` | get an API token (not for MFA accounts) |
| GET, POST | `/candidates/` |  |
| GET, PUT, PATCH, DELETE | `/candidates/{id}/` | delete needs owner or admin |
| GET | `/candidates/{id}/facts/` | profile sections |
| POST | `/candidates/{id}/documents/` | multipart `file`; returns extraction, merges nothing |
| GET, POST | `/resumes/` | create needs `candidate`, optional `template`, `name` |
| GET | `/resumes/{id}/` |  |
| POST | `/resumes/{id}/ats/` | `title`, `description` |
| GET | `/resumes/{id}/export/{fmt}/` | pdf, docx, txt, md, json |
| GET, POST | `/jobs/` | `?q=` |
| GET | `/jobs/{id}/` |  |
| GET | `/jobs/{id}/match/{candidate_id}/` | score and eligibility |
| GET, POST | `/applications/` | create is idempotent per candidate and job; `?state=` |
| GET | `/applications/{id}/` |  |
| POST | `/applications/{id}/approve/` | 409 if a safeguard blocks |
| POST | `/applications/{id}/cancel/` |  |
| GET | `/notifications/` |  |
| GET | `/analytics/` |  |
| GET | `/schema/` | OpenAPI 3 |

Errors are JSON with `error.status`, `error.detail` and `error.request_id`. Requests are rate limited.
Other tenants' objects return 404, or 403 when named in a request body.
