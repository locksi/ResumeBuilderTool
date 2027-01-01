"""Outgoing mail configuration: the environment by default, or an operator's saved settings."""

from django.conf import settings
from django.core.mail import get_connection

from apps.accounts.services import decrypt, encrypt
from apps.core.models import SystemSetting

KEY = "smtp"
SECURITY = ("none", "starttls", "ssl")


def effective() -> dict:
    row = SystemSetting.objects.filter(key=KEY).first()
    if row and row.value.get("host"):
        return {**row.value, "source": "saved"}
    security = "ssl" if settings.EMAIL_USE_SSL else "starttls" if settings.EMAIL_USE_TLS else "none"
    return {
        "host": settings.EMAIL_HOST,
        "port": settings.EMAIL_PORT,
        "username": settings.EMAIL_HOST_USER,
        "security": security,
        "sender": settings.DEFAULT_FROM_EMAIL,
        "source": "environment",
    }


def save(host: str, port: int, username: str, password: str, security: str, sender: str) -> None:
    if security not in SECURITY or not 0 < port < 65536:
        raise ValueError("Choose a port and a security setting from the list.")
    if username and security == "none":
        raise ValueError("A password would be sent unencrypted; choose STARTTLS or SSL.")
    row = SystemSetting.objects.filter(key=KEY).first()
    old = row.value if row else {}
    stored = encrypt(password) if password else old.get("password", "") if (old.get("host"), old.get("port")) == (host, port) else ""
    value = {"host": host, "port": port, "username": username, "password": stored, "security": security, "sender": sender}
    SystemSetting.objects.update_or_create(key=KEY, defaults={"value": value})


def clear() -> None:
    SystemSetting.objects.filter(key=KEY).delete()


def connection():
    """None means Django's configured backend, which is also what tests capture."""
    current = effective()
    if current["source"] == "environment":
        return None
    return get_connection(
        "django.core.mail.backends.smtp.EmailBackend",
        host=current["host"],
        port=current["port"],
        username=current["username"],
        password=decrypt(current["password"]) if current.get("password") else "",
        use_tls=current["security"] == "starttls",
        use_ssl=current["security"] == "ssl",
        timeout=20,
    )
