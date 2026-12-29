from django.db import models

from apps.core.models import BaseModel


class ATSAssessment(BaseModel):
    candidate = models.ForeignKey("candidates.Candidate", on_delete=models.CASCADE, related_name="ats_assessments")
    resume_version = models.ForeignKey("resumes.ResumeVersion", null=True, blank=True, on_delete=models.CASCADE, related_name="assessments")
    job = models.ForeignKey("jobs.Job", null=True, blank=True, on_delete=models.SET_NULL)
    overall = models.FloatField()
    result = models.JSONField()
    scoring_version = models.CharField(max_length=12)

    class Meta:
        ordering = ["-created_at"]
