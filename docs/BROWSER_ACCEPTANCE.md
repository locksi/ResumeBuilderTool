# Browser acceptance (M17)

`tests/test_browser.py` drives Chromium against a live server with synthetic data only. It is part of `uv run pytest`.

```bash
CP_SCREENSHOTS=docs/screenshots uv run pytest tests/test_browser.py
```

Recorded run, 2027-01-01: full suite 184 passed, 5 skipped, including the 5 browser tests.

Phase 3, 2027-01-02: one more test opens the new screens (suggested changes, saved searches, application timeline,
analytics, AI settings, extension access, members, account) at the three sizes.

## What is exercised

| Area | Actions in the browser |
|---|---|
| Every page | Crawl from the dashboard at 1366×900, 820×1180 and 390×844: no HTTP error, no console or script error, no sideways page scroll, every form control named |
| Layout and theme | Mobile menu opens; theme toggle changes colours and is remembered |
| Account | Register, confirm address from the emailed link, reset password, change password, sign in and out, save settings, start MFA setup |
| Candidates | Create, add and delete a section item, consent, grant and remove access, upload, review and merge extraction, download original, export, delete |
| Resumes | Build, autosave, add and move sections, AI rewrite and summary (mock, labelled), save version, compare, restore, export PDF, DOCX, TXT, MD, JSON |
| Jobs | Add, sync, stop and remove a source; paste a vacancy; filter and sort; save, exclude, match, interview preparation |
| Applications | Prepare, approve, hand back, assisted submission with proof, download documents and email draft, status change, withdraw |
| Letters, messages, ATS | Edit, regenerate, export; .eml upload and pasted message; analyse a version, an upload and an optimisation |
| Other | Analytics with CSV and XLSX, notifications, AI provider test and limits, mailbox check and disconnect, kill switch |
| Access limits | A person given one candidate sees that one only, read-only, with 403 and 404 pages |

Every named route in `config/urls.py` was requested except `email_oauth_callback`, which needs a real Google or Microsoft account
(covered with a mock in `tests/test_mailbox.py`).

## Defects found and fixed

- Extraction dropped the closing bracket of names such as "Harbour Legal (fictional)".
- No way in the interface to give a limited user access to one candidate.
- "Screening Answers" was missing from the navigation.
- No favicon (a console 404 on every page), no custom 403, 404 or 500 page, no loading indicator.

## Not covered

- Chromium only; no Firefox or Safari, and no physical phone or tablet.
- Automated checks, plus a visual look at a few of the screenshots. No usability study and no full accessibility audit (contrast, screen readers).
- Not every combination of every form field; validation errors are mostly covered by the server-side tests.
- OAuth mailbox connection, and real AI models through the interface (see `docs/AI_PROVIDERS.md` for live model tests).

The end-to-end run with new inputs is in [FINAL_REPORT.md](FINAL_REPORT.md).

## Screenshots

All show synthetic data.

| | |
|---|---|
| ![ai-settings](screenshots/ai-settings.png)<br>ai-settings | ![analytics](screenshots/analytics.png)<br>analytics |
| ![application-review](screenshots/application-review.png)<br>application-review | ![assisted-application](screenshots/assisted-application.png)<br>assisted-application |
| ![ats-before-after](screenshots/ats-before-after.png)<br>ats-before-after | ![candidate-profile](screenshots/candidate-profile.png)<br>candidate-profile |
| ![dashboard-light](screenshots/dashboard-light.png)<br>dashboard-light | ![email-settings](screenshots/email-settings.png)<br>email-settings |
| ![job-detail](screenshots/job-detail.png)<br>job-detail | ![jobs-dark](screenshots/jobs-dark.png)<br>jobs-dark |
| ![mobile-application](screenshots/mobile-application.png)<br>mobile-application | ![mobile-jobs](screenshots/mobile-jobs.png)<br>mobile-jobs |
| ![mobile-menu](screenshots/mobile-menu.png)<br>mobile-menu | ![notifications](screenshots/notifications.png)<br>notifications |
| ![recruiter-messages](screenshots/recruiter-messages.png)<br>recruiter-messages | ![resume-editor](screenshots/resume-editor.png)<br>resume-editor |
| ![review-extraction](screenshots/review-extraction.png)<br>review-extraction | |

### Phase 3

| | |
|---|---|
| ![suggested changes](screenshots/suggested-changes-desktop.png)<br>suggested changes | ![saved searches](screenshots/saved-searches-desktop.png)<br>saved searches |
| ![AI settings](screenshots/ai-settings-desktop.png)<br>AI settings | ![extension access](screenshots/extension-access-desktop.png)<br>extension access |
| ![members](screenshots/members-tablet.png)<br>members, tablet | ![account](screenshots/account-mobile.png)<br>account, mobile |
| ![timeline](screenshots/application-timeline-mobile.png)<br>application timeline, mobile | |
