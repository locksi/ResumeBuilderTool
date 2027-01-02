# Security and account controls (Phase 3)

This is a review by the developer of the code, with automated checks. **It is not an independent security review or a
penetration test, and one is still needed before real users' data is put in a public deployment.**

## What a person can do

| Control | Where |
|---|---|
| Authenticator MFA, with ten single-use recovery codes (stored as keyed hashes, shown once) | Settings |
| See signed-in browsers and sign them out; revoke the API token | Settings |
| Revoke browser extension access | Settings → Browser extension |
| Download account data; download or delete one candidate with their files | Settings; candidate page |
| Delete the account and any workspace only they belong to | Settings |
| Grant or withdraw consent per candidate (external AI, automatic submission, mail analysis, sending by email) | Candidate page |
| Disconnect a mailbox or sending account | Settings → Email |
| Read and export the audit log of workspaces they own or administer | Administration |
| Add, change and remove workspace members (a workspace keeps at least one owner) | Settings → Workspace members |

Failed sign-ins, password changes and document downloads are recorded; turning MFA off, using a recovery code and
changing the password also send a notice to the account's address.

Operators: `DATA_RETENTION_DAYS` removes old exports and evidence files;
`manage.py rotate_encryption_key` rewrites stored secrets after `FIELD_ENCRYPTION_KEY` changes
(`FIELD_ENCRYPTION_OLD_KEYS` holds the previous key meanwhile).

## Checked automatically

- Every web route that takes an identifier, requested with another workspace's records (`tests/test_tenant_isolation.py`).
- Secrets encrypted at rest and never returned to the page; extension tokens and recovery codes stored only as hashes.
- Session revocation, recovery code reuse, account deletion and key rotation (`tests/test_account_security.py`).
- CI: dependency audit, secret scan of the history, lint including Bandit rules.

## Known gaps

- **CVE-2026-137940 (Pillow `ImageMath`)**: on 2027-01-02 the newest release, 13.0.0, is still affected. The application
  does not import `ImageMath`; uploaded images are only opened for OCR. CI ignores this one identifier; remove the
  exception when a fixed release exists.
- Recovery codes are keyed with `DJANGO_SECRET_KEY`: changing it invalidates them (and sessions).
- Account deletion does not rewrite existing backups; they age out on the operator's schedule.
- Audit entries of a deleted workspace are kept, without the person's account attached.
- No malware scanning unless ClamAV is configured; uploads are otherwise marked "not scanned".
- The tenant sweep covers web routes. API and extension endpoints are covered by their own tests, not by this sweep.
