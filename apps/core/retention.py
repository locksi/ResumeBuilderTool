"""Optional retention. Off unless DATA_RETENTION_DAYS is set; records are kept, their bulky personal files go."""

import datetime as dt

from django.conf import settings
from django.utils import timezone

from apps.applications.models import SubmissionEvidence
from apps.resumes.models import ResumeExport

from . import audit
from .storage import delete_private

FINISHED = ["REJECTED", "WITHDRAWN", "EXPIRED", "CANCELLED", "OFFER_ACCEPTED", "OFFER_DECLINED"]


def purge_old_files(days: int | None = None) -> dict:
    days = settings.DATA_RETENTION_DAYS if days is None else days
    if days <= 0:
        return {"exports": 0, "evidence": 0}
    cutoff = timezone.now() - dt.timedelta(days=days)
    exports = ResumeExport.objects.filter(created_at__lt=cutoff)  # can be generated again from the saved version
    count = 0
    for export in exports:
        delete_private(export.path)
        count += 1
    exports.delete()
    shots = 0
    old = SubmissionEvidence.objects.filter(created_at__lt=cutoff, application__state__in=FINISHED).exclude(screenshot_path="")
    for evidence in old:
        delete_private(evidence.screenshot_path)
        evidence.screenshot_path = ""
        evidence.save(update_fields=["screenshot_path", "updated_at"])
        shots += 1
    if count or shots:
        audit.record("retention.purged", exports=count, evidence=shots, days=days)
    return {"exports": count, "evidence": shots}
