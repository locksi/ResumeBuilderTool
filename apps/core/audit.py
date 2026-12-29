from .models import AuditEvent


def record(action: str, actor=None, target=None, organization_id=None, **details) -> AuditEvent:
    if organization_id is None and target is not None:
        organization_id = getattr(target, "organization_id", None)
        candidate = getattr(target, "candidate", None)
        if organization_id is None and candidate is not None:
            organization_id = candidate.organization_id
    return AuditEvent.objects.create(
        action=action,
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        organization_id=organization_id,
        target_type=type(target).__name__ if target is not None else "",
        target_id=str(target.pk) if target is not None else "",
        details=details,
    )
