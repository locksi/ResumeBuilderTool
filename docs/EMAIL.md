# Email

## Outgoing notifications
Confirmation, review, problem, recruiter-reply, follow-up and daily-summary messages go through an outbox with
retries. The mail server comes from `EMAIL_*` variables, or from **Settings → Email** (operator only; the password is
encrypted). A server that is not local receives nothing unless `EMAIL_ALLOW_REAL=1`.

## Mailbox monitoring (read only)
Needs the candidate's email-monitoring consent. Checked every 15 minutes or with "Check now". Only messages that match
a submitted application, or read as a reply about one, are stored.

| Provider | Setup | Verified |
|---|---|---|
| IMAP | server, user, app password (TLS required) | round trip against a local GreenMail server |
| Gmail | register an OAuth client; scope `gmail.readonly`; set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | mocked only |
| Microsoft 365 / Outlook | register an app; delegated `Mail.Read`, `offline_access`; set `MS_CLIENT_ID`, `MS_CLIENT_SECRET` | mocked only |

Redirect URI: `<SITE_URL>/settings/email/oauth/gmail/callback/` (or `microsoft`). Google treats `gmail.readonly` as a
restricted scope; publishing an app beyond test users requires Google's verification. Sending through the Gmail or
Graph APIs is not implemented; use SMTP.

Local test server:

```bash
docker run --rm --network host -e GREENMAIL_OPTS='-Dgreenmail.setup.test.all -Dgreenmail.hostname=127.0.0.1 -Dgreenmail.auth.disabled' greenmail/standalone:2.1.3
```

Classification is rule based. A status changes automatically only for a rejection or interview invitation that
clearly matches one application; everything else waits for you under Recruiter Messages.
