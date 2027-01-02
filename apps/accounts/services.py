import base64
import hashlib

import pyotp
from cryptography.fernet import Fernet, MultiFernet
from django.conf import settings
from django.core import signing
from django.db import transaction

from .models import Membership, Organization, User


def _fernet() -> MultiFernet:
    key = settings.FIELD_ENCRYPTION_KEY
    if not key:
        # Derived fallback so development works; production should set FIELD_ENCRYPTION_KEY.
        key = base64.urlsafe_b64encode(hashlib.sha256(f"field:{settings.SECRET_KEY}".encode()).digest()).decode()
    # Older keys only decrypt. `manage.py rotate_encryption_key` rewrites every value with the current one.
    return MultiFernet([Fernet(k) for k in (key, *settings.FIELD_ENCRYPTION_OLD_KEYS)])


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet().decrypt(value.encode()).decode()


@transaction.atomic
def register_user(email: str, password: str, workspace: str = "") -> User:
    user = User.objects.create_user(email, password)
    org = Organization.objects.create(name=workspace or "My workspace")
    Membership.objects.create(user=user, organization=org, role=Membership.Role.OWNER)
    return user


def current_organization(user) -> Organization | None:
    membership = user.memberships.select_related("organization").order_by("created_at").first()
    return membership.organization if membership else None


def verification_token(user) -> str:
    return signing.dumps({"u": user.pk, "e": user.email}, salt="email-verify")


def verify_email_token(token: str) -> bool:
    try:
        data = signing.loads(token, salt="email-verify", max_age=3 * 86400)
    except signing.BadSignature:
        return False
    return bool(User.objects.filter(pk=data["u"], email=data["e"]).update(email_verified=True))


def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_valid(secret: str, code: str) -> bool:
    return pyotp.TOTP(secret).verify((code or "").replace(" ", ""), valid_window=1)
