from django.conf import settings as django_settings
from django.db import models

from apps.candidates.models import Candidate
from apps.core.models import BaseModel


class Resume(BaseModel):
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE, related_name="resumes")
    name = models.CharField(max_length=160)
    template = models.CharField(max_length=30, default="ats_standard")
    settings = models.JSONField(default=dict, blank=True)
    draft = models.JSONField()  # autosaved working copy
    job = models.ForeignKey("jobs.Job", null=True, blank=True, on_delete=models.SET_NULL, related_name="resumes")

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return self.name


class ResumeVersion(BaseModel):
    """Immutable snapshot."""

    resume = models.ForeignKey(Resume, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField()
    content = models.JSONField()
    template = models.CharField(max_length=30)
    settings = models.JSONField(default=dict)
    profile_version = models.PositiveIntegerField()
    checksum = models.CharField(max_length=64)
    note = models.CharField(max_length=200, blank=True)
    meta = models.JSONField(default=dict, blank=True)  # job version, AI provider/model, prompt version
    created_by = models.ForeignKey(django_settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-number"]
        constraints = [models.UniqueConstraint(fields=["resume", "number"], name="uniq_resume_version")]


class ChangeProposal(BaseModel):
    """Suggested edits for one vacancy, waiting for the candidate to accept or reject each."""

    resume = models.ForeignKey(Resume, on_delete=models.CASCADE, related_name="proposals")
    job = models.ForeignKey("jobs.Job", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    base = models.JSONField()
    changes = models.JSONField(default=list)
    rejected = models.JSONField(default=list)  # suggestions the fact check refused, with the reason
    status = models.CharField(max_length=10, default="open")  # open / applied / discarded
    accepted = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-created_at"]


class ResumeExport(BaseModel):
    version = models.ForeignKey(ResumeVersion, on_delete=models.CASCADE, related_name="exports")
    format = models.CharField(max_length=5)
    path = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64)
    validation = models.JSONField(default=dict)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["version", "format"], name="uniq_version_format")]
