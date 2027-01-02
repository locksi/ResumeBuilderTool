"""Environment-driven settings. No secrets are stored in this file."""

import os
import sys
from decimal import Decimal
from pathlib import Path
from urllib.parse import unquote, urlparse

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


TESTING = "pytest" in sys.modules
if not TESTING:
    _load_dotenv(BASE_DIR / ".env")


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def env_bool(name: str, default: bool = False) -> bool:
    return env(name, "1" if default else "0").lower() in ("1", "true", "yes")


def env_list(name: str, default: str = "") -> list[str]:
    return [v.strip() for v in env(name, default).split(",") if v.strip()]


DEBUG = env_bool("DJANGO_DEBUG")
SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if DEBUG or TESTING:
        SECRET_KEY = "insecure-development-only-key-" + "x" * 32
    else:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set when DJANGO_DEBUG=0")
ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")
SITE_URL = env("SITE_URL", "http://localhost:8000").rstrip("/")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.admin",
    "django.contrib.postgres",
    "rest_framework",
    "rest_framework.authtoken",
    "drf_spectacular",
    "apps.core",
    "apps.accounts",
    "apps.candidates",
    "apps.documents",
    "apps.resumes",
    "apps.ai_engine",
    "apps.ats_engine",
    "apps.jobs",
    "apps.applications",
    "apps.notifications",
    "apps.analytics",
    "apps.api",
    "apps.web",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "apps.core.middleware.RequestIDMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.core.middleware.TimezoneMiddleware",
    "apps.core.middleware.SessionRegistryMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.middleware.SecurityHeadersMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]


def _database() -> dict:
    url = urlparse(env("DATABASE_URL", "postgres://careerpilot:careerpilot@localhost:5432/careerpilot"))
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": url.path.lstrip("/"),
        "USER": unquote(url.username or ""),
        "PASSWORD": unquote(url.password or ""),
        "HOST": url.hostname or "localhost",
        "PORT": str(url.port or 5432),
        "CONN_MAX_AGE": 60,
    }


DATABASES = {"default": _database()}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REDIS_URL = env("REDIS_URL", "redis://localhost:6379/0")
if TESTING:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}}

AUTH_USER_MODEL = "accounts.User"
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LOGIN_URL = "/accounts/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/accounts/login/"

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
# FILE_UPLOAD_PERMISSIONS (0600) is for private uploads; collected static assets must stay readable by the server.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        "OPTIONS": {"file_permissions_mode": 0o644, "directory_permissions_mode": 0o755},
    },
}

# Private files are only ever served through authorised views; there is no MEDIA_URL.
PRIVATE_STORAGE_ROOT = Path(env("PRIVATE_STORAGE_ROOT", str(BASE_DIR / "private")))
S3_BUCKET = env("S3_BUCKET")
S3_ENDPOINT_URL = env("S3_ENDPOINT_URL")
S3_REGION = env("S3_REGION")
S3_ENCRYPT = env_bool("S3_ENCRYPT")
# Skill extraction models. They run locally on the CPU; switching them off falls back to the word lists.
NLP_TAGGER = env_bool("NLP_TAGGER", True)
NLP_EMBEDDINGS = env_bool("NLP_EMBEDDINGS", True)
NLP_MODEL_DIR = env("NLP_MODEL_DIR", str(BASE_DIR / "models"))
NLP_THREADS = int(env("NLP_THREADS", "2"))
DATA_RETENTION_DAYS = int(env("DATA_RETENTION_DAYS", "0"))  # 0 keeps everything
MAX_UPLOAD_BYTES = int(env("MAX_UPLOAD_MB", "10")) * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
FILE_UPLOAD_PERMISSIONS = 0o600
CLAMAV_COMMAND = env("CLAMAV_COMMAND")
FIELD_ENCRYPTION_KEY = env("FIELD_ENCRYPTION_KEY")
FIELD_ENCRYPTION_OLD_KEYS = [k for k in env("FIELD_ENCRYPTION_OLD_KEYS", "").split(",") if k]

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_COOKIES = env_bool("SECURE_COOKIES")
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = SECURE_COOKIES
TRUST_PROXY = env_bool("TRUST_PROXY")
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
X_FRAME_OPTIONS = "DENY"
# Set these once TLS is in front of the application (compose.prod.yaml does).
SECURE_HSTS_SECONDS = int(env("SECURE_HSTS_SECONDS", "0"))
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT")
SECURE_REDIRECT_EXEMPT = [r"^health/$", r"^ready/$", r"^metrics$"]

EMAIL_ALLOW_REAL = env_bool("EMAIL_ALLOW_REAL")
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = env("EMAIL_HOST", "localhost")
EMAIL_PORT = int(env("EMAIL_PORT", "1025"))
EMAIL_HOST_USER = env("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS")
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL")
EMAIL_TIMEOUT = 20
# Mail server names that may resolve to private addresses, for local test servers.
MAIL_PRIVATE_HOSTS = env_list("MAIL_PRIVATE_HOSTS")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "careerpilot@localhost")

CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_TIME_LIMIT = 600
CELERY_TASK_SOFT_TIME_LIMIT = 540
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_ROUTES = {"apps.applications.tasks.submit_application": {"queue": "submission"}}
CELERY_BEAT_SCHEDULE = {
    "discover-jobs": {"task": "apps.jobs.tasks.run_due_sources", "schedule": 900.0},
    "expire-jobs": {"task": "apps.jobs.tasks.expire_jobs", "schedule": 3600.0},
    "deliver-outbox": {"task": "apps.notifications.tasks.deliver_outbox", "schedule": 60.0},
    "auto-prepare": {"task": "apps.applications.tasks.auto_prepare", "schedule": 1800.0},
    "check-mailboxes": {"task": "apps.notifications.tasks.check_mailboxes", "schedule": 900.0},
    "follow-ups": {"task": "apps.notifications.tasks.follow_ups", "schedule": 86400.0},
    "upcoming-reminders": {"task": "apps.notifications.tasks.upcoming_reminders", "schedule": 3600.0},
    "heartbeat": {"task": "apps.core.tasks.heartbeat", "schedule": 60.0, "args": ["celery"]},
    "heartbeat-submission": {
        "task": "apps.core.tasks.heartbeat",
        "schedule": 60.0,
        "args": ["submission"],
        "options": {"queue": "submission"},
    },
    "purge-old-files": {"task": "apps.core.tasks.purge_old_files", "schedule": 86400.0},
    "exchange-rates": {"task": "apps.jobs.tasks.refresh_exchange_rates", "schedule": 86400.0},
    "daily-summary": {"task": "apps.notifications.tasks.daily_summaries", "schedule": 86400.0},
    "weekly-summary": {"task": "apps.notifications.tasks.weekly_summaries", "schedule": 604800.0},
    "reconcile-stuck-submissions": {"task": "apps.applications.tasks.reconcile_stuck", "schedule": 600.0},
}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.TokenAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 25,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.UserRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"user": "600/hour"},
    "EXCEPTION_HANDLER": "apps.api.errors.exception_handler",
}
SPECTACULAR_SETTINGS = {"TITLE": "CareerPilot AI API", "VERSION": "v1", "SERVE_INCLUDE_SCHEMA": False}

AI_PROVIDER = env("AI_PROVIDER", "mock")
AI_MODEL = env("AI_MODEL")
AI_FALLBACK_PROVIDER = env("AI_FALLBACK_PROVIDER")
AI_DAILY_BUDGET_USD = Decimal(env("AI_DAILY_BUDGET_USD", "2.00"))
AI_MONTHLY_BUDGET_USD = Decimal(env("AI_MONTHLY_BUDGET_USD", "20.00"))
AI_CANDIDATE_DAILY_BUDGET_USD = Decimal(env("AI_CANDIDATE_DAILY_BUDGET_USD", "1"))
AI_REQUESTS_PER_MINUTE = int(env("AI_REQUESTS_PER_MINUTE", "60"))
AI_PRICE_PER_MTOK = env("AI_PRICE_PER_MTOK")

CHROMIUM_EXECUTABLE = env("CHROMIUM_EXECUTABLE", "")
AUTOMATION_ALLOWED_HOSTS = env_list("AUTOMATION_ALLOWED_HOSTS")
GLOBAL_KILL_SWITCH = env_bool("GLOBAL_KILL_SWITCH")
METRICS_TOKEN = env("METRICS_TOKEN")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"context": {"()": "apps.core.logging.ContextFilter"}},
    "formatters": {"json": {"()": "apps.core.logging.JsonFormatter"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json", "filters": ["context"]}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
    "loggers": {name: {"level": "WARNING"} for name in ("weasyprint", "fontTools", "pdfminer")},
}
