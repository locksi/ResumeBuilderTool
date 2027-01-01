# Production readiness (M18)

Measured on 2027-01-01 on a 4-CPU development container. Nothing here was measured on production hardware, and no
public or cloud deployment exists.

## Verdict
Suitable for a trial by one team on one host, behind TLS, with automatic submission left off. Not ready to offer to
the public: there has been no independent security review, and account recovery for lost MFA devices is manual.

## Verified
| Area | How | Result |
|---|---|---|
| One application, many workers | 8 threads submit it at once | sent once (`tests/test_concurrency.py`) |
| Limits across workers | 3 queued applications, daily limit 1 | **failed before the fix** (3 sent), now none exceed the limit |
| Broker outage or lost message | unit test | stays `QUEUED`, sent again by the reconciler; never retried once claimed |
| Compose stack | `scripts/smoke_compose.py` | mock submission confirmed through the submission worker; e-mail reached Mailpit |
| Backup and restore | deleted all candidates, applications and files, then restored | same counts: 6 candidates, 1 application, 4 files |
| Dependency outage | stopped Redis, then PostgreSQL | `/ready/` 503, then 200 after restart |
| TLS override | self-signed certificate | redirect to HTTPS, HSTS, secure cookies |
| S3 storage | `moto` in-process S3 | save, read, upload copy, delete, SSE header. **No real bucket or MinIO tested** |
| Retention and full export | `tests/test_operations.py` | pass |

## Load
`scripts/load_test.py`, one signed-in user's pages, straight to gunicorn (3 sync workers, demonstration data):

| Concurrent | Requests/s | Median | p95 | p99 | Failures |
|---|---|---|---|---|---|
| 5 | 145 | 29 ms | 68 ms | 83 ms | 0 |
| 20 | 152 | 126 ms | 176 ms | 207 ms | 0 |
| 50 | 152 | 323 ms | 404 ms | 494 ms | 0 |

Throughput is flat from 20 users, so the three web workers are the limit. This does not cover uploads, PDF rendering,
AI calls, large data sets, or nginx rate limits.

## Dependency review
`pip-audit` on the locked runtime dependencies reports one advisory:

**Pillow 13.0.0, CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9).** `ImageMath` integer divide or modulo by -1 can crash the
process. 13.0.0 is the newest release on PyPI and no fixed version is published.

- Exposure: none found. Neither this code nor any installed dependency imports `ImageMath`.
- Mitigation applied: uploaded images are opened as PNG or JPEG only, so the TIFF input the advisory needs is refused.
- Options: upgrade when a fixed release appears (`uv lock --upgrade-package pillow`, run the tests); or patch from
  source, which is not worthwhile at this exposure.

Container base images and OS packages were not scanned.

## Monitoring
`/metrics` adds submission attempts, failing mailboxes, worker heartbeat age and queue depth. Rules are in
`infrastructure/monitoring/alerts.yml`; they show in Prometheus only, because no Alertmanager is configured.
Prometheus and Grafana were not re-run with the new rules.

## Open before real use
- Independent security test; malware scanning is off unless `CLAMAV_COMMAND` is set.
- No MFA recovery codes, account self-deletion or dead-letter queue.
- Backups are not encrypted or scheduled by the scripts; an S3 bucket needs its own backup.
- Secrets come from `.env`; there is no secret manager or key rotation for `FIELD_ENCRYPTION_KEY`.
- Single host: no high availability.
