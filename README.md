# CareerPilot AI

Resume engineering, ATS-compatibility analysis, job matching and a controlled application workflow, built with Django.
It keeps a verified master profile, builds resumes only from facts in that profile, finds vacancies through permitted
public APIs and feeds, monitors a mailbox if you connect one, and prepares applications that a person approves (sent
by web form on allowed hosts, or by email from your own account). A browser extension helps fill forms. Automatic submission exists, is off by default, and only
runs against hosts an operator has explicitly allowed.

Current state: see [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md) and [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md).

## What it does not do

- It does not submit to Greenhouse, Lever, Ashby, LinkedIn, Indeed, Workday or any other real platform. Those are
  read-only sources or manual hand-offs.
- It does not solve CAPTCHAs, pass MFA, or evade anti-bot controls. It stops and asks you.
- ATS scores are internal estimates, not any employer's score.

## Run with Docker

```bash
cp .env.example .env   # set DJANGO_SECRET_KEY and POSTGRES_PASSWORD
```

```bash
docker compose up -d --build
```

Open http://localhost:8080 and register. Mail sent by the app appears at http://localhost:8025.
To load three fictional candidates into your workspace:

```bash
docker compose exec web python manage.py seed_demo you@example.com
```

## Install on a new machine

The Docker route needs only Docker Engine with the Compose plugin
([install instructions per distribution](https://docs.docker.com/engine/install/)) and Git. For development without
Docker, on Ubuntu 24.04 or Debian 13 the system packages are:

```bash
sudo apt-get install -y postgresql postgresql-contrib redis-server tesseract-ocr libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core fonts-liberation
```

Add the pgvector package that matches your PostgreSQL version (`postgresql-<version>-pgvector`). These package lists
have not been tried on a freshly installed machine, and ARM64 has not been tested.

## Upgrade and roll back

Back up first (`scripts/backup.sh`). To upgrade, pull and run `docker compose up -d --build`; migrations run before the
app starts. To roll back, check out the previous commit, rebuild, and restore the backup taken before the upgrade
(`scripts/restore.sh <folder> --yes`).

## Run for development

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/), PostgreSQL 16 with pgvector, Redis, and Tesseract.

```bash
uv sync && cp .env.example .env
```

```bash
uv run python scripts/fetch_models.py
```

```bash
uv run python manage.py migrate && uv run python manage.py runserver
```

Set `DJANGO_DEBUG=1` in `.env` for local development. Background work needs a worker and the scheduler:

```bash
uv run celery -A config worker -Q celery,submission -l info
```

```bash
uv run celery -A config beat -l info
```

## Tests

```bash
uv run playwright install chromium
```

```bash
uv run pytest
```

See [docs/TESTING.md](docs/TESTING.md).

## Documentation

| Topic | File |
|---|---|
| Using the application | [docs/USER_GUIDE.md](docs/USER_GUIDE.md) |
| Architecture and decisions | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DECISIONS.md](docs/DECISIONS.md) |
| Data model and API | [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md), [docs/API_REFERENCE.md](docs/API_REFERENCE.md) |
| ATS engine, AI providers | [docs/ATS_ENGINE.md](docs/ATS_ENGINE.md), [docs/AI_PROVIDERS.md](docs/AI_PROVIDERS.md) |
| Job sources, submission adapters | [docs/JOB_SOURCES.md](docs/JOB_SOURCES.md), [docs/APPLICATION_ADAPTERS.md](docs/APPLICATION_ADAPTERS.md) |
| Readiness and results | [docs/PHASE_3_FINAL_REPORT.md](docs/PHASE_3_FINAL_REPORT.md), [docs/REAL_WORLD_CAPABILITIES.md](docs/REAL_WORLD_CAPABILITIES.md), [docs/FINAL_REPORT.md](docs/FINAL_REPORT.md), [docs/ROADMAP.md](docs/ROADMAP.md) |
| Evaluations | [docs/EXTERNAL_ATS_BENCHMARK.md](docs/EXTERNAL_ATS_BENCHMARK.md), [docs/JOB_RANKING_EVALUATION.md](docs/JOB_RANKING_EVALUATION.md), [docs/MODEL_BENCHMARK.md](docs/MODEL_BENCHMARK.md) |
| Email applications, browser extension | [docs/EMAIL_APPLICATIONS.md](docs/EMAIL_APPLICATIONS.md), [docs/BROWSER_EXTENSION.md](docs/BROWSER_EXTENSION.md) |
| Operations | [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), [docs/RECOVERY.md](docs/RECOVERY.md) |
| Security and privacy | [SECURITY.md](SECURITY.md), [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md), [docs/PRIVACY.md](docs/PRIVACY.md) |
