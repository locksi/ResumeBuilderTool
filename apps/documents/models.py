from django.db import models

from apps.candidates.models import Candidate
from apps.core.models import BaseModel


class Document(BaseModel):
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="documents")
    original_name = models.CharField(max_length=255)
    path = models.CharField(max_length=255)
    mime = models.CharField(max_length=100)
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    text = models.TextField(blank=True)
    ocr_used = models.BooleanField(default=False)
    scan_status = models.CharField(max_length=12, default="not_scanned")  # clean / not_scanned

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["candidate", "sha256"], name="uniq_candidate_document")]

    def __str__(self):
        return self.original_name


class DocumentExtraction(BaseModel):
    document = models.OneToOneField(Document, on_delete=models.CASCADE, related_name="extraction")
    data = models.JSONField()
    conflicts = models.JSONField(default=list, blank=True)
    merged_at = models.DateTimeField(null=True, blank=True)
