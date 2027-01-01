# Backup and recovery

```bash
scripts/backup.sh
```

Writes `backups/<timestamp>/` with a database dump, private files and checksums. It contains personal data.

```bash
scripts/restore.sh backups/<timestamp> --yes
```

Stops the app, replaces the database and files, and restarts. Tested once on a local stack: after deleting all
candidates and files, the same counts returned. Keep `.env` (especially `FIELD_ENCRYPTION_KEY`) separately; without it
MFA secrets cannot be decrypted.

## Incidents
| Symptom | Action |
|---|---|
| Unwanted submissions | Administration → global kill switch, or `GLOBAL_KILL_SWITCH=1` |
| `SUBMISSION_UNCERTAIN` | Check with the employer or your mail, then record yes or no. Do not resubmit first |
| Stuck in `SUBMITTING` | a scheduled task moves it to uncertain |
| Mail not arriving | check outbox status on the Notifications page; non-local SMTP needs `EMAIL_ALLOW_REAL=1` |
| Source failing | the last error is shown on the Jobs page |
| After restore | applications submitted after the backup are unknown to the system; check mail before enabling automation |

| Stuck in `QUEUED` | the reconciler sends it to the worker again after 15 minutes |

`/metrics` reports queue depth and worker heartbeat age. There is no dead-letter queue.
