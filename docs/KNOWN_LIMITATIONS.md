# Known limitations

## Not built (NOT_STARTED)
- Submission adapters for any real recruitment platform.
- Gmail API (OAuth), Microsoft Graph and IMAP mail monitoring. Recruiter mail is pasted or uploaded as `.eml`.
- S3-compatible storage backend; Alpine.js.
- Neural embeddings in matching and ATS scoring (available through the AI gateway, not yet used there).
- Job sources beyond Greenhouse, Lever, Ashby, Remotive, URL and paste.
- Undo/redo and side-by-side preview of the original document.
- Screens for ATS weights and custom cron schedules.
- MFA recovery codes, account self-deletion, automatic data retention.
- Dead-letter queue and Celery queue monitoring.
- SaaS features: billing, subscriptions, plans (DEFERRED, milestone 10).

## Built with limits
- Parsing relies on English headings and dated job entries. Unusual layouts need manual correction in review.
- The skill list is curated. Other requirements are only picked up from lines marked as requirements; recall on
  third-party annotated sentences is 0.13 to 0.19 ([ATS_EVALUATION.md](ATS_EVALUATION.md)).
- Similarity is lexical. Eligibility reads advertisement text with rules and can miss conditions; it is not immigration advice.
- The integrity check cannot verify every kind of claim.
- DOCX length cannot be measured, so the page limit is computed from the PDF layout.
- Anthropic, OpenAI and Gemini have not been called live. Ollama was verified with one 1.5B model only.
- The AI fact check compares words and figures; it cannot tell when a rewording changes meaning.
- The submission adapter has only met the local mock site. Real forms with custom widgets, iframes or
  script-built uploads may not work, and will stop for review or fail.
- Browser interception re-sends request bodies; unusual uploads that cannot be reproduced are blocked.
- The larger evaluation set was written by the developer; no third party has validated it and no real applicants'
  documents were used.
- No load, accessibility or independent security testing. UI checked by HTTP tests, not by a person across browsers.
- No real platform submission exists: Greenhouse, Lever and Ashby need the employer's key. Applications there are
  completed by the person, and their record of it is not independently verified.
- Gmail and Microsoft sign-in have never been run against the real services.
