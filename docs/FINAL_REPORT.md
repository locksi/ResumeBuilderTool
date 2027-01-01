# CareerPilot AI: Phase 2 final report

2027-01-01. Branch `claude/stoic-franklin-n3e3uj`. The software, its tests, its fictional inputs and this report have the
same author, so none of this is an independent review.

## In short
- The workflow from uploaded resume to confirmed submission and e-mail runs end to end, against a local stand-in
  employer site. **No real job application or real e-mail was sent.**
- No recruitment platform reviewed lets an applicant's tool submit through its API, so real applications are
  assisted: the product prepares everything and the person sends it.
- Ready for a single-team trial on one host with automatic submission off. Not ready to offer to the public.

## Requirements
Per-requirement table: [REQUIREMENTS_MATRIX.md](REQUIREMENTS_MATRIX.md).

| Verified locally | Tested with mocks | Partial | Not started | Blocked | Deferred | Implemented, untested |
|---|---|---|---|---|---|---|
| 88 | 12 | 48 | 7 | 2 | 3 | 1 |

The seven not started: account deletion and account data export, session management, draft replies and follow-ups,
response-time and AI-cost analytics, company information from authorised sources, an icon library, and milestone tags.
The two blocked need an employer's platform key.

## Test results
| Check | Result |
|---|---|
| `pytest` on the final code | 197 passed, 5 skipped (live external tests) |
| Line coverage of `apps` | 91% (run made just before two expected location strings in tests were updated) |
| `ruff check`, `ruff format --check`, `mypy apps config` | clean |
| M11 baseline, for comparison | 123 passed, 4 skipped, 92% coverage |
| Live tests | Ollama inference (M12) and four job APIs (M11), run separately; not re-run at the end |

Load, backup, restore and outage results are in [PRODUCTION_READINESS.md](PRODUCTION_READINESS.md).

## End-to-end acceptance (`tests/test_acceptance.py`)
Inputs: `fixtures/acceptance/` (a fictional Jamaican logistics coordinator and a supply chain vacancy).

| Step | Result |
|---|---|
| Upload a PDF, extract, review, merge | both jobs, degree, certificate and skills in the profile |
| Discover the vacancy from the employer's careers page (schema.org data) | found |
| Eligibility and match | ELIGIBLE, match 79.8 |
| Tailor resume, check ATS compatibility | estimate 78.4 before and 78.4 after: tailoring did not raise it |
| Missing qualifications | SAP and forklift reported, and not written into either document |
| Cover letter and package | generated; AI was the labelled mock, no model ran |
| Approval | required: match and ATS estimate are below the automatic thresholds |
| Submission | the stand-in site received name, e-mail, phone, resume and cover letter; reference `MOCK-0001` |
| Confirmation, notification, dashboard | state `AWAITING_RESPONSE`; e-mail captured in the test outbox, without attachments (opt-in) |

Two substitutions: the public-address check admits the one local host, and the submission worker runs inside the test.
The separate worker, Redis and SMTP path was exercised in the Compose stack during M18 with `scripts/smoke_compose.py`.

The first runs failed or showed defects, now fixed:
1. A country given as `JM` in the vacancy data was not understood, so eligibility was "unclear".
2. Uploaded files reached the employer with random storage names.
3. A skill wrapped across two PDF lines became two skills.

## ATS benchmark
110 resumes and 110 vacancies written by the developer, split into development and test
([ATS_EVALUATION.md](ATS_EVALUATION.md)). Test split:

| Measure | Before M13 | Now |
|---|---|---|
| Resume field accuracy | 0.844 | 0.976 |
| Skills extraction F1 | 0.79 | 0.87 |
| Requirement extraction F1 | 0.48 | 0.89 |
| Missing required credential F1 | 0.34 | 0.86 |
| Relevant resumes in top 5, ATS estimate / all-minilm embeddings | 0.302 / 0.655 | 0.389 / 0.655 |
| Unsupported claim caught in a resume (recall) | 0.27 | 0.64 |

On third-party annotated vacancy sentences skill recall is only 0.13 to 0.19. The ATS figure is an internal estimate
and has not been compared with any employer's system.

## Browser acceptance
[BROWSER_ACCEPTANCE.md](BROWSER_ACCEPTANCE.md): every page at desktop, tablet and phone size, both themes, and the main
actions, in Chromium. Every named route was requested except the OAuth callback.

## Integrations

| Integration | State |
|---|---|
| Greenhouse, Lever, Ashby, Remotive | discovery, read live (read-only) |
| Remote OK, We Work Remotely, Job Bank, Jamaican OSC circulars, RSS | discovery, read live (read-only) |
| Employer careers pages | discovery, local stand-in only |
| CaribbeanJobs | none: no feed or permission found |
| LinkedIn, Indeed and similar | paste or URL by the person only |
| Submission to any real platform | none; assisted ([APPLICATION_INTEGRATIONS.md](APPLICATION_INTEGRATIONS.md)) |
| Ollama | real local inference verified |
| Anthropic, OpenAI, Gemini | mocks only: no keys |
| SMTP, IMAP | local test servers only |
| Gmail, Microsoft Graph | mocks only: no OAuth clients |
| S3-compatible storage | `moto` only |

## Production readiness
[PRODUCTION_READINESS.md](PRODUCTION_READINESS.md). Open: independent security review, MFA recovery, account deletion,
alert delivery, encrypted scheduled backups, a real S3 test, and the unfixed Pillow advisory (no path to it found).

## Remaining limitations
[KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md); next steps in [ROADMAP.md](ROADMAP.md).

## Installation
[README](../README.md#run-with-docker): copy `.env.example` to `.env`, set the secrets, `docker compose up -d --build`.
Production TLS: [DEPLOYMENT.md](DEPLOYMENT.md). The image build was run here with an extra certificate this sandbox
needs; it was not run on a clean machine.

## Screenshots
Synthetic data. Other screens are in [BROWSER_ACCEPTANCE.md](BROWSER_ACCEPTANCE.md).

### 1-review-extraction
![1-review-extraction](screenshots/acceptance/1-review-extraction.png)

### 2-verified-profile
![2-verified-profile](screenshots/acceptance/2-verified-profile.png)

### 3-discovered-and-matched
![3-discovered-and-matched](screenshots/acceptance/3-discovered-and-matched.png)

### 4-prepared-application
![4-prepared-application](screenshots/acceptance/4-prepared-application.png)

### 5-confirmed
![5-confirmed](screenshots/acceptance/5-confirmed.png)

### 6-notification
![6-notification](screenshots/acceptance/6-notification.png)

### 7-dashboard
![7-dashboard](screenshots/acceptance/7-dashboard.png)

