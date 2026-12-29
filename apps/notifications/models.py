from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class NotificationOutbox(BaseModel):
    """Written in the same transaction as the event; delivered later by a worker."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    candidate = models.ForeignKey("candidates.Candidate", null=True, blank=True, on_delete=models.CASCADE)
    kind = models.CharField(max_length=30)
    dedupe_key = models.CharField(max_length=200, unique=True)
    subject = models.CharField(max_length=250)
    body = models.TextField()
    attachments = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, default="pending", db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=200, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class RecruiterMessage(BaseModel):
    candidate = models.ForeignKey("candidates.Candidate", on_delete=models.CASCADE, related_name="recruiter_messages")
    application = models.ForeignKey("applications.Application", null=True, blank=True, on_delete=models.SET_NULL, related_name="messages")
    message_id = models.CharField(max_length=255)
    sender = models.CharField(max_length=255)
    subject = models.CharField(max_length=300)
    body = models.TextField()
    classification = models.CharField(max_length=30)
    confidence = models.FloatField()
    association_confidence = models.FloatField(default=0)
    needs_review = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["candidate", "message_id"], name="uniq_recruiter_message")]
