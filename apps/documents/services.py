import datetime as dt

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.candidates.models import (
    Certification,
    Education,
    Employment,
    Language,
    Project,
    Skill,
    VerificationStatus,
)
from apps.core import audit
from apps.core.storage import delete_private, save_private

from .files import InvalidDocument, extract_text, scan_for_malware, validate_upload
from .models import Document, DocumentExtraction
from .parsing import find_conflicts, parse_resume


def import_document(candidate, name: str, data: bytes, actor=None) -> Document:
    extension, mime = validate_upload(name, data)
    scan = scan_for_malware(data)
    text, ocr_used = extract_text(extension, data)
    text = text.replace("\x00", "")
    path, digest = save_private(f"documents/{candidate.pk}", extension, data)
    try:
        with transaction.atomic():
            document = Document.objects.create(
                candidate=candidate,
                original_name=name[-255:],
                path=path,
                mime=mime,
                size=len(data),
                sha256=digest,
                text=text,
                ocr_used=ocr_used,
                scan_status=scan,
            )
            parsed = parse_resume(text)
            DocumentExtraction.objects.create(document=document, data=parsed, conflicts=find_conflicts(parsed, candidate))
    except IntegrityError:
        delete_private(path)
        raise InvalidDocument("This exact file has already been uploaded for this candidate.")
    audit.record("document.imported", actor=actor, target=document, ocr=ocr_used)
    return document


def _date(value):
    return dt.date.fromisoformat(value) if value else None


@transaction.atomic
def merge_extraction(extraction: DocumentExtraction, approved: dict, actor) -> dict:
    """Copy user-reviewed items into the master profile as USER_CONFIRMED facts with provenance."""
    if extraction.merged_at:
        raise InvalidDocument("This extraction has already been merged.")
    candidate = extraction.document.candidate
    now = timezone.now()

    def provenance(item):
        return {
            "source_document": extraction.document,
            "source_text": item.get("source_text", ""),
            "extracted_at": extraction.created_at,
            "confidence": item.get("confidence", 1.0),
            "status": VerificationStatus.USER_CONFIRMED,
        }

    counts = dict.fromkeys(["employment", "education", "certifications", "skills", "languages", "projects"], 0)
    for field, value in approved.get("contact", {}).items():
        if field in ("full_name", "email", "phone", "linkedin_url", "github_url") and value:
            setattr(candidate, field, value)
    if approved.get("summary"):
        candidate.summary = approved["summary"]
    candidate.save()
    for item in approved.get("employment", []):
        _, created = Employment.objects.get_or_create(
            candidate=candidate,
            title=item["title"],
            employer=item.get("employer", ""),
            start_date=_date(item.get("start_date")),
            defaults={
                "end_date": _date(item.get("end_date")),
                "is_current": item.get("is_current", False),
                "kind": item.get("kind", "work"),
                "bullets": item.get("bullets", []),
                "location": item.get("location", ""),
                **provenance(item),
            },
        )
        counts["employment"] += created
    for item in approved.get("education", []):
        _, created = Education.objects.get_or_create(
            candidate=candidate,
            degree=item["degree"],
            institution=item.get("institution", ""),
            defaults={"end_date": _date(item.get("end_date")), "in_progress": item.get("in_progress", False), **provenance(item)},
        )
        counts["education"] += created
    for item in approved.get("certifications", []):
        _, created = Certification.objects.get_or_create(
            candidate=candidate,
            name=item["name"],
            defaults={
                "issuer": item.get("issuer", ""),
                "issued": _date(item.get("issued")),
                "expires": _date(item.get("expires")),
                "kind": item.get("kind", "certification"),
                **provenance(item),
            },
        )
        counts["certifications"] += created
    for item in approved.get("skills", []):
        if not candidate.skills.filter(name__iexact=item["name"]).exists():
            Skill.objects.create(candidate=candidate, name=item["name"][:100], category=item.get("category", "")[:40], **provenance(item))
            counts["skills"] += 1
    for item in approved.get("languages", []):
        _, created = Language.objects.get_or_create(
            candidate=candidate, name=item["name"], defaults={"level": item.get("level", ""), **provenance(item)}
        )
        counts["languages"] += created
    for item in approved.get("projects", []):
        _, created = Project.objects.get_or_create(
            candidate=candidate, name=item["name"], defaults={"bullets": item.get("bullets", []), **provenance(item)}
        )
        counts["projects"] += created
    extraction.merged_at = now
    extraction.save(update_fields=["merged_at", "updated_at"])
    candidate.touch_profile()
    audit.record("document.merged", actor=actor, target=extraction.document, counts=counts)
    return counts
