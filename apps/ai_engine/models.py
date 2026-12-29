from django.db import models

from apps.core.models import BaseModel


class AIRequest(BaseModel):
    """Usage and cost ledger. Prompts are not stored; cached responses are keyed by a hash."""

    candidate = models.ForeignKey("candidates.Candidate", null=True, blank=True, on_delete=models.CASCADE, related_name="ai_requests")
    task = models.CharField(max_length=40)
    provider = models.CharField(max_length=20)
    model = models.CharField(max_length=80, blank=True)
    prompt_version = models.CharField(max_length=20)
    cache_key = models.CharField(max_length=64, db_index=True)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=6, default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=10, default="ok")  # ok / error / cached
    error = models.CharField(max_length=200, blank=True)
    response = models.JSONField(null=True, blank=True)
