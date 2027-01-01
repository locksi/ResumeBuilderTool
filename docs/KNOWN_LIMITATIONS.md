# Known limitations

## Not built (NOT_STARTED)
- Submission adapters for any real recruitment platform.
- A CaribbeanJobs source (no feed or permission found).
- Alpine.js.
- Neural embeddings in matching and ATS scoring (available through the AI gateway, not yet used there).
- Undo/redo and side-by-side preview of the original document.
- Screens for ATS weights and custom cron schedules.
- MFA recovery codes, account self-deletion.
- Dead-letter queue; alert delivery (rules exist, no Alertmanager).
- SaaS features: billing, subscriptions, plans (DEFERRED, milestone 10).

## Built with limits
- S3 storage has only been tested against an in-process imitation (`moto`).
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
- Load was measured for page reads only; no accessibility or independent security testing. The interface is tested in Chromium only
  ([BROWSER_ACCEPTANCE.md](BROWSER_ACCEPTANCE.md)).
- No real platform submission exists: Greenhouse, Lever and Ashby need the employer's key. Applications there are
  completed by the person, and their record of it is not independently verified.
- Gmail and Microsoft sign-in have never been run against the real services.
- Vacancy pay, deadlines and sponsorship are read from wording and can be wrong or missed. Sources can change their
  format, and feed sources read at most 15 detail pages per sync.
