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
1. Terminate TLS at nginx, set `SECURE_COOKIES=1`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `SITE_URL`.
   Keep `web` in `ALLOWED_HOSTS` if Prometheus scrapes it.
2. Set long random `DJANGO_SECRET_KEY` and `FIELD_ENCRYPTION_KEY`; keep them out of Git.
3. Real mail needs SMTP settings **and** `EMAIL_ALLOW_REAL=1`; otherwise mail to non-local servers is held.
4. Schedule `scripts/backup.sh`; encrypt the output.
5. Leave `AUTOMATION_ALLOWED_HOSTS` empty unless you are authorised to automate a specific site.

Files live on a local volume; running `web` on several hosts needs an object-storage backend that does not exist yet.
