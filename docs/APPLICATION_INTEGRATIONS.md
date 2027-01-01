# Application integrations

Checked against the platforms' own developer documentation on 2027-01-01.

| Platform | Official way to submit | Available to an applicant? | What CareerPilot does |
|---|---|---|---|
| Greenhouse | `POST /v1/boards/{board}/jobs/{id}` with Basic Auth using the **Job Board API key** ([docs](https://developers.greenhouse.io/job-board.html)) | No, the key is the employer's | Assisted |
| Lever | `POST /postings/:posting/apply`, authenticated with the employer's API key or OAuth ([docs](https://hire.lever.co/developer/documentation)) | No | Assisted |
| Ashby | `applicationForm.submit`, needs a key with `candidatesWrite` ([docs](https://developers.ashbyhq.com/reference/applicationformsubmit)) | No | Assisted |
| Remotive, Remote OK, We Work Remotely | none found for applicants | No | Assisted, link to the posting |
| Job Bank | the method stated on each posting | | Assisted |
| Jamaican government circulars | email or post to the address in the circular | Yes, from the applicant's own mailbox | Assisted, with an unsent `.eml` draft |
| LinkedIn, Indeed | automated applying is against their terms | No | Assisted only |
| An employer form on an `AUTOMATION_ALLOWED_HOSTS` host | browser form filling | Only where you have permission | Automated, behind every gate below |

No employer key, OAuth grant or written automation permission was available, so no real platform submission has been
built or run. The automated path has only ever run against local mock sites.

## Assisted application
The application page shows the tailored resume and cover letter to download, the letter as text, prepared screening
answers, the application link, and, where the posting asks for email, the address and an unsent draft with both
attachments. You then record a reference, a note and optionally a screenshot or receipt. That record is stored as
**your report**, not as a confirmation the system verified. The application is then tracked like any other.

## Gates on automatic submission
Off by default. It needs: automatic submission switched on, candidate consent, dry run switched off, thresholds met,
verified eligibility, no unanswered question, every mandatory requirement evidenced, no kill switch or risk flag, and
an allow-listed host.

## Modes
| Mode | Prepares packages by itself | Submits without approval |
|---|---|---|
| Manual | never | never |
| Hybrid (default) | only with "auto prepare" on | only if nothing asked for is missing and no AI wording was used, and the gates pass |
| Automatic | only with "auto prepare" on | if the gates pass |

## Your edits
"Prepare again" keeps a resume version or cover letter you edited. Statements in them that the profile does not
support are listed as review reasons, so they are not sent without you seeing them. Tick "Discard my edits" to
regenerate.
