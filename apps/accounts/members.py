"""Who belongs to a workspace and what they may do. Owners manage owners; admins manage everyone else."""

from django.db import transaction

from apps.candidates.models import CandidateAccess
from apps.core import audit

from .models import Membership, User

MANAGERS = (Membership.Role.OWNER, Membership.Role.ADMIN)


def _role_of(user, organization) -> str:
    membership = Membership.objects.filter(user=user, organization=organization).first()
    return membership.role if membership else ""


def _check(actor, organization, *roles: str) -> None:
    mine = _role_of(actor, organization)
    if mine not in MANAGERS:
        raise PermissionError("Only a workspace owner or admin can manage members")
    if Membership.Role.OWNER in roles and mine != Membership.Role.OWNER:
        raise PermissionError("Only an owner can give or take away the owner role")


@transaction.atomic
def add(actor, organization, email: str, role: str) -> Membership:
    if role not in Membership.Role.values:
        raise ValueError("Unknown role")
    _check(actor, organization, role)
    user = User.objects.filter(email__iexact=email.strip(), is_active=True).first()
    if user is None:
        raise ValueError("No account has that email address. Ask them to register first.")
    membership, created = Membership.objects.get_or_create(user=user, organization=organization, defaults={"role": role})
    if not created:
        raise ValueError("That person is already a member")
    audit.record("member.added", actor=actor, organization_id=organization.pk, member=user.pk, role=role)
    return membership


@transaction.atomic
def change(actor, membership: Membership, role: str | None) -> None:
    """Give a member another role, or remove them when role is None."""
    organization = membership.organization
    if role is not None and role not in Membership.Role.values:
        raise ValueError("Unknown role")
    _check(actor, organization, membership.role, role or "")
    owners = Membership.objects.select_for_update().filter(organization=organization, role=Membership.Role.OWNER)
    if membership.role == Membership.Role.OWNER and role != Membership.Role.OWNER and len(owners) <= 1:
        raise ValueError("A workspace must keep at least one owner")
    member = membership.user_id
    if role is None:
        CandidateAccess.objects.filter(user=membership.user, candidate__organization=organization).delete()
        membership.delete()
        audit.record("member.removed", actor=actor, organization_id=organization.pk, member=member)
    else:
        membership.role = role
        membership.save(update_fields=["role", "updated_at"])
        audit.record("member.role_changed", actor=actor, organization_id=organization.pk, member=member, role=role)
