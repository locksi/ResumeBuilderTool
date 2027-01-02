# Applications by email

For vacancies that ask for applications to be emailed. This is separate from notification mail: it uses the candidate's
own account and its own record of what was sent.

## Setting up

1. On the candidate's profile, grant **Send applications by email from my account**.
2. Under Settings → Email → Sending applications, connect SMTP (host, port, STARTTLS or SSL, app password), or Gmail or
   Microsoft 365 with OAuth. Gmail needs the `gmail.send` scope and Microsoft `Mail.Send`; register your own OAuth app and
   add the redirect URIs `<SITE_URL>/settings/email/oauth/gmail_send/callback/` and `.../microsoft_send/callback/`.
3. Real delivery also needs `EMAIL_ALLOW_REAL=1`. Without it only a local development mailbox receives anything.
4. The application policy's **dry run** is on by default. While it is on, the message is built and not sent.

## What happens

The recipient, subject line, reference, required attachments, file format and deadline are read from the advertisement.
The recipient is only ever an address the advertisement gives for applications; other addresses on the page are ignored
and an address cannot be typed in. The application page shows the exact message and its attachments before approval.
Resume and cover letter are generated as usual (Word versions when the posting asks for Word only). Certificates,
transcripts, identification and references are attached only if the candidate uploaded them and you add them.

Nothing is sent when: consent is withdrawn, a kill switch is on, the vacancy has closed, a required attachment is
missing, a daily, weekly or per-company limit is reached, or the same message already went to that address. Without a
person's approval it is also held unless the recipient's domain matches the site the vacancy was published on or the
employer's name.

## What the statuses mean

| Status | Meaning |
|---|---|
| Queued | Recorded, about to be handed over |
| Accepted by mail server | The server took the message. It is not proof that anyone received or read it |
| Delivered | A delivery notice said so (few servers send one) |
| Acknowledged | The employer replied that the application arrived; only now is it "confirmed" |
| Bounced | A non-delivery report quoting the Message-ID came back; the application is marked failed |
| Failed | The server refused it; nothing was sent |
| Unknown | The connection failed during sending. It is never resent automatically; check and record what you find |

Bounces and replies are seen when the candidate's mailbox is connected for monitoring, or when the `.eml` is uploaded
under Recruiter Messages.

## Verification

`tests/test_email_applications.py` runs the whole path against a small SMTP server on localhost: send, acknowledgement,
bounce, refusal, dropped connection, withdrawal of consent, kill switch, closed vacancy, dry run, missing attachment.
**Gmail and Microsoft Graph sending have not been run against the live services** (no credentials), and no message has
been sent to a real employer.
