# Application adapters

| Platform | Discover | Prepare documents | Fill form | Submit | Confirm |
|---|---|---|---|---|---|
| Greenhouse, Lever, Ashby, Remotive | yes | yes | no | manual | manual |
| URL or pasted vacancy | n/a | yes | no | manual | manual |
| Generic HTML form, allow-listed host | n/a | yes | yes | yes | yes |
| LinkedIn, Indeed, Glassdoor, Workday, iCIMS, Taleo, SuccessFactors | no | no | no | no | no |

The generic adapter has been exercised **only against the local mock site** (`tests/mock_site`): single page,
multi-step, dynamic questions, uploads, validation errors, redirects, CAPTCHA, sign-in, MFA, dropped connection and
ambiguous result. Status: TESTED_WITH_MOCKS.

## Enabling it for a site
Add the host to `AUTOMATION_ALLOWED_HOSTS` only when you are authorised to automate it. Then a candidate also needs:
automatic mode, automatic submission enabled, dry run off, and `auto_submit` consent.

## When it stops
CAPTCHA, password or MFA prompts, a required question with no approved or factual answer, sensitive or legal
questions, no single submit button, more than ten steps, any kill switch, limit or exclusion.

No confirmation after pressing submit means `SUBMISSION_UNCERTAIN`. It is never retried.
