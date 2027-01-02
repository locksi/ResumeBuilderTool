import datetime as dt
import io
import json
import zipfile
from pathlib import Path

from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.forms.models import model_to_dict

from apps.core import audit
from apps.core.storage import delete_private, read_private

from .models import SECTION_MODELS, TRUSTED_STATUSES, Candidate


def trusted(queryset):
    return queryset.filter(status__in=TRUSTED_STATUSES)


def total_experience_years(candidate, today: dt.date | None = None) -> float:
    """Union of trusted employment date ranges, so overlapping jobs are not double counted."""
    today = today or dt.date.today()
    return union_years(
        [
            (job.start_date, job.end_date or today)
            for job in trusted(candidate.employment.all())
            if job.start_date and (job.end_date or job.is_current)
        ]
    )


def union_years(periods: list[tuple[dt.date, dt.date]]) -> float:
    """Length of the union of date ranges, so that overlapping ones are counted once."""
    days, cursor = 0, None
    for start, end in sorted(periods):
        start = max(start, cursor) if cursor else start
        if end > start:
            days += (end - start).days
            cursor = end
    return round(days / 365.25, 1)


def export_candidate(candidate) -> dict:
    data = {"candidate": model_to_dict(candidate)}
    if hasattr(candidate, "preference"):
        data["preference"] = model_to_dict(candidate.preference)
    for key in SECTION_MODELS:
        data[key] = [model_to_dict(row) for row in getattr(candidate, key).all()]
    data["resumes"] = [
        {"name": r.name, "versions": [{"number": v.number, "content": v.content} for v in r.versions.all()]}
        for r in candidate.resumes.all()
    ]
    data["applications"] = [
        {"job": a.job.title, "company": a.job.company, "state": a.state, "created_at": a.created_at}
        for a in candidate.applications.select_related("job")
    ]
    data["screening_answers"] = [model_to_dict(a) for a in candidate.screening_answers.all()]
    data["consents"] = [{"kind": c.kind, "granted_at": c.created_at, "revoked_at": c.revoked_at} for c in candidate.consents.all()]
    data["supporting_documents"] = [{"kind": d.kind, "filename": d.filename} for d in candidate.supporting_documents.all()]
    data["recruiter_messages"] = [
        {"received": m.created_at, "sender": m.sender, "subject": m.subject, "body": m.body} for m in candidate.recruiter_messages.all()
    ]
    data["appointments"] = [
        {"job": a.job.title, "kind": item.kind, "due_at": item.due_at, "details": item.details, "done_at": item.done_at}
        for a in candidate.applications.select_related("job")
        for item in a.appointments.all()
    ]
    data["application_emails"] = [
        {"job": a.job.title, "recipient": e.recipient, "subject": e.subject, "status": e.status, "created_at": e.created_at}
        for a in candidate.applications.select_related("job")
        for e in a.emails.all()
    ]
    return json.loads(json.dumps(data, cls=DjangoJSONEncoder))


def export_archive(candidate) -> bytes:
    """The JSON export plus every stored file, as a ZIP."""
    files = [(f"documents/{d.pk}-{d.original_name}", d.path) for d in candidate.documents.all()]
    files += [(f"supporting/{d.pk}-{d.filename}", d.path) for d in candidate.supporting_documents.all()]
    for application in candidate.applications.all():
        files += [(f"applications/{application.pk}/{d.filename}", d.path) for d in application.documents.all()]
        files += [
            (f"applications/{application.pk}/evidence-{e.pk}{Path(e.screenshot_path).suffix}", e.screenshot_path)
            for e in application.evidence.all()
            if e.screenshot_path
        ]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("candidate-export.json", json.dumps(export_candidate(candidate), indent=2))
        for name, path in files:
            try:
                archive.writestr(name.replace("..", "_"), read_private(path))
            except FileNotFoundError:
                archive.writestr(name + ".missing.txt", "The stored file could not be found.")
    return buffer.getvalue()


@transaction.atomic
def delete_candidate(candidate: Candidate, actor) -> None:
    """Delete the candidate and every stored file belonging to them."""
    paths = [d.path for d in candidate.documents.all()]
    paths += [d.path for d in candidate.supporting_documents.all()]
    paths += [e.path for r in candidate.resumes.all() for v in r.versions.all() for e in v.exports.all()]
    for application in candidate.applications.all():
        paths += [d.path for d in application.documents.all()]
        paths += [e.screenshot_path for e in application.evidence.all()]
    org_id, pk = candidate.organization_id, str(candidate.pk)
    candidate.applications.all().delete()
    candidate.delete()
    transaction.on_commit(lambda: [delete_private(p) for p in paths])  # type: ignore[func-returns-value]
    audit.record("candidate.deleted", actor=actor, organization_id=org_id, candidate_id=pk)
