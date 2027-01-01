from django.db import models

from apps.core.models import BaseModel


class ProviderSetting(BaseModel):
    """Server-wide connection settings saved by an operator. Blank fields fall back to the environment."""

    name = models.CharField(max_length=20, unique=True)
    enabled = models.BooleanField(default=True)
    base_url = models.CharField(max_length=300, blank=True)
    api_key_encrypted = models.TextField(blank=True)
    default_model = models.CharField(max_length=120, blank=True)
    input_price = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)
    output_price = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)
    last_check = models.JSONField(default=dict, blank=True)
    last_check_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.name


class TaskRoute(BaseModel):
    """Which provider and model handle one task, and what to try if that fails."""

    task = models.CharField(max_length=40, unique=True)
    provider = models.CharField(max_length=20)
    model = models.CharField(max_length=120, blank=True)
    fallback_provider = models.CharField(max_length=20, blank=True)
    fallback_model = models.CharField(max_length=120, blank=True)

    def __str__(self):
        return f"{self.task} -> {self.provider}"


class AIRequest(BaseModel):
    """Usage and cost ledger. Prompts are not stored; cached responses are keyed by a hash."""

    candidate = models.ForeignKey("candidates.Candidate", null=True, blank=True, on_delete=models.CASCADE, related_name="ai_requests")
    task = models.CharField(max_length=40)
    provider = models.CharField(max_length=20)
    model = models.CharField(max_length=120, blank=True)
    prompt_version = models.CharField(max_length=20)
    cache_key = models.CharField(max_length=64, db_index=True)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=6, default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=10, default="ok")  # ok / error / cached
    error = models.CharField(max_length=200, blank=True)
    response = models.JSONField(null=True, blank=True)
