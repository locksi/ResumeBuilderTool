"""Recovery codes, sessions, account export and account deletion."""

import hashlib
import hmac
import secrets
from importlib import import_module

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.candidates.models import Candidate
from apps.candidates.services import delete_candidate, export_candidate
from apps.core import audit
from apps.core.models import AuditEvent

from .models import Membership, RecoveryCode, User, UserSession

ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no characters that are easily confused
RECOVERY_CODES = 10


def _digest(code: str) -> str:
    normal = code.replace("-", "").replace(" ", "").lower()
    return hmac.new(settings.SECRET_KEY.encode(), normal.encode(), hashlib.sha256).hexdigest()


@transaction.atomic
def new_recovery_codes(user) -> list[str]:
    """Replace the account's codes. The plain codes exist only in the return value."""
    codes = ["-".join("".join(secrets.choice(ALPHABET) for _ in range(5)) for _ in range(2)) for _ in range(RECOVERY_CODES)]
    user.recovery_codes.all().delete()
    RecoveryCode.objects.bulk_create([RecoveryCode(user=user, digest=_digest(c)) for c in codes])
    return codes


def use_recovery_code(user, code: str) -> bool:
    # One UPDATE, so the same code cannot be used by two requests at once.
    return bool(user.recovery_codes.filter(digest=_digest(code or ""), used_at__isnull=True).update(used_at=timezone.now()))


def end_session(record: UserSession) -> None:
    import_module(settings.SESSION_ENGINE).SessionStore(record.session_key).delete()
    record.delete()


def end_other_sessions(user, keep: str | None) -> int:
    records = list(user.browser_sessions.exclude(session_key=keep or ""))
    for record in records:
        end_session(record)
    return len(records)


def export_account(user) -> dict:
    managed = user.memberships.filter(role__in=["owner", "admin"]).values_list("organization_id", flat=True)
    return {
        "account": {
            "email": user.email,
            "timezone": user.timezone,
            "email_verified": user.email_verified,
            "joined": user.date_joined.isoformat(),
        },
        "workspaces": [{"name": m.organization.name, "role": m.role} for m in user.memberships.select_related("organization")],
        "sessions": [
            {"browser": s.user_agent, "address": s.address, "last_seen": s.last_seen_at.isoformat()} for s in user.browser_sessions.all()
        ],
        "extension_access": [{"name": t.name, "created": t.created_at.isoformat()} for t in user.extension_tokens.all()],
        "notifications": [{"subject": n.subject, "created": n.created_at.isoformat()} for n in user.notifications.all()[:1000]],
        "activity": [{"action": e.action, "at": e.created_at.isoformat()} for e in AuditEvent.objects.filter(actor=user)[:5000]],
        "candidates": [export_candidate(c) for c in Candidate.objects.filter(organization_id__in=managed)],
    }


def deletion_blocks(user) -> list[str]:
    """Workspaces that would be left with members but nobody in charge."""
    problems = []
    for membership in user.memberships.filter(role="owner").select_related("organization"):
        others = Membership.objects.filter(organization=membership.organization).exclude(user=user)
        if others.exists() and not others.filter(role="owner").exists():
            problems.append(f"Give another member of {membership.organization.name} the owner role first")
    return problems


@transaction.atomic
def delete_account(user: User) -> None:
    """Delete the account, and every workspace nobody else belongs to, with its candidates and files."""
    if problems := deletion_blocks(user):
        raise ValueError("; ".join(problems))
    for membership in user.memberships.select_related("organization"):
        organization = membership.organization
        if Membership.objects.filter(organization=organization).exclude(user=user).exists():
            continue
        for candidate in Candidate.objects.filter(organization=organization):
            delete_candidate(candidate, user)
        organization.delete()
    end_other_sessions(user, None)
    audit.record("account.deleted", user_id=user.pk)
    user.delete()
