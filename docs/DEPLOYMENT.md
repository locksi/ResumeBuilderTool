# Deployment

## Compose services
`postgres` (pgvector), `redis`, `migrate` (one-off), `web`, `worker`, `submission-worker`, `scheduler`, `nginx`,
`development-mail` (Mailpit). Optional: `docker compose --profile monitoring up -d` adds Prometheus and Grafana
(set `METRICS_TOKEN` and `GRAFANA_PASSWORD`).

Ports bind to 127.0.0.1. Status: VERIFIED_IN_LOCAL_ENVIRONMENT, including a mock submission and e-mail through the
containers, and backup and restore. No public or cloud deployment has been done.

## Smoke test
Start a `mock-site` service running `python -m tests.mock_site.server 8765` (mount `./tests`), set
`AUTOMATION_ALLOWED_HOSTS=mock-site:8765`, then:

```bash
docker compose exec -T web python manage.py shell < scripts/smoke_compose.py
```

It creates a throwaway user and demonstration data, so run it only on a test stack.

## Going to production
1. Use the TLS override: put `fullchain.pem` and `privkey.pem` in a folder, then
   `TLS_CERT_DIR=/path docker compose -f compose.yaml -f compose.prod.yaml up -d`. It sets secure cookies, the HTTPS
   redirect and HSTS. Set `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` and `SITE_URL` for your domain.
   Keep `web` in `ALLOWED_HOSTS` if Prometheus scrapes it.
2. Set long random `DJANGO_SECRET_KEY` and `FIELD_ENCRYPTION_KEY`; keep them out of Git.
3. Real mail needs SMTP settings **and** `EMAIL_ALLOW_REAL=1`; otherwise mail to non-local servers is held.
4. Schedule `scripts/backup.sh`; encrypt the output.
5. Leave `AUTOMATION_ALLOWED_HOSTS` empty unless you are authorised to automate a specific site.

Files live on a local volume. For S3-compatible storage set `S3_BUCKET` (and `S3_ENDPOINT_URL`, `S3_REGION`,
`S3_ENCRYPT`, `AWS_*` as needed). Existing files are not moved for you, and `backup.sh` does not back up the bucket.
See [PRODUCTION_READINESS.md](PRODUCTION_READINESS.md).

## Upgrading to Phase 3
1. Back up first (`scripts/backup.sh`).
2. Apply migrations (`python manage.py migrate`; the Compose `migrate` service does it).
3. Outside Docker, fetch the ranking models once: `python scripts/fetch_models.py` (47 MB; the image build does it).
   Without them the Recommended screen falls back to word matching. The skill tagger ships with the source.
4. Restart `scheduler` as well as `web` and the workers: there is a new hourly reminder task.
5. Optional: `FIELD_ENCRYPTION_OLD_KEYS` for key rotation, `NLP_THREADS` (default 2).

Extraction used about 300 MB more memory per process that loads the model; check the Compose memory limits on a small host.
