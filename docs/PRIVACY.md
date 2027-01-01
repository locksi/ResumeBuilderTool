# Privacy

**Stored:** account details, candidate profile and preferences, uploaded documents and extracted text, generated
resumes and letters, applications with answers and evidence, recruiter messages you import, audit events, AI usage
records.

**Leaves the system only when you enable it:** AI providers (per-candidate `external_ai` consent; contact details
redacted, but names and work history are sent), allow-listed application sites (`auto_submit` consent), your SMTP
server (notifications; document attachments only if you opt in). Job-source requests carry no candidate data, except
that a search term you configure is sent to the provider.

**Controls:** consent can be revoked; a candidate's data exports as JSON, or as a ZIP with the stored files; deleting a
candidate removes records and stored files (backups keep them until rotated). `DATA_RETENTION_DAYS` (off by default)
deletes generated exports and evidence screenshots of finished applications after that many days; uploads and records
stay. There is no account self-deletion screen. This is not legal advice; assess your obligations before storing other
people's data.
