"""Effective AI configuration: what is saved in the database, falling back to environment settings."""

import os
from decimal import Decimal, InvalidOperation

from django.conf import settings

from apps.accounts.services import decrypt
from apps.core.models import SystemSetting

from .models import ProviderSetting, TaskRoute
from .providers import PROVIDERS, ProviderConfig, ProviderError

TASKS = {
    "rewrite_bullets": "Reword resume bullet points",
    "professional_summary": "Draft a professional summary",
    "cover_letter": "Polish a cover letter",
    "interview_questions": "Suggest interview questions",
    "extract_requirements": "Suggest requirements the built-in extraction missed",
    "embeddings": "Embeddings for semantic similarity",
}
BUDGET_KEY = "ai_budgets"


def provider_config(name: str) -> ProviderConfig:
    provider = PROVIDERS[name]
    config = provider.env_config()
    if settings.AI_PRICE_PER_MTOK:
        config.input_price, config.output_price = [Decimal(p) for p in settings.AI_PRICE_PER_MTOK.split(",")]
    if name == settings.AI_PROVIDER and settings.AI_MODEL:
        config.model = settings.AI_MODEL
    saved = ProviderSetting.objects.filter(name=name).first()
    if saved:
        config.enabled = saved.enabled
        config.base_url = saved.base_url or config.base_url
        config.api_key = decrypt(saved.api_key_encrypted) if saved.api_key_encrypted else config.api_key
        config.model = saved.default_model or config.model
        if saved.input_price is not None and saved.output_price is not None:
            config.input_price, config.output_price = saved.input_price, saved.output_price
    return config


def route(task: str) -> list[tuple[str, str]]:
    """Ordered (provider, model) attempts. An empty model means the provider's default."""
    saved = TaskRoute.objects.filter(task=task).first()
    if saved:
        chain = [(saved.provider, saved.model), (saved.fallback_provider, saved.fallback_model)]
    elif task == "embeddings":
        chain = []  # lexical similarity unless a route is chosen
    else:
        chain = [(settings.AI_PROVIDER, ""), (settings.AI_FALLBACK_PROVIDER, "")]
    return [(name, model) for name, model in chain if name]


def budgets() -> dict:
    saved = SystemSetting.objects.filter(key=BUDGET_KEY).first()
    values = saved.value if saved else {}

    def money(key, default):
        try:
            return Decimal(str(values[key]))
        except (KeyError, InvalidOperation):
            return Decimal(str(default))

    return {
        "daily": money("daily", settings.AI_DAILY_BUDGET_USD),
        "monthly": money("monthly", settings.AI_MONTHLY_BUDGET_USD),
        "candidate_daily": money("candidate_daily", settings.AI_CANDIDATE_DAILY_BUDGET_USD),
        "requests_per_minute": int(values.get("requests_per_minute", settings.AI_REQUESTS_PER_MINUTE)),
    }


def describe(task: str) -> dict:
    """What a user will get if they press an AI button for this task."""
    chain = route(task)
    if not chain:
        return {"provider": "", "simulated": False, "external": False, "label": "not configured"}
    name, model = chain[0]
    provider = PROVIDERS.get(name)
    if provider is None:
        return {"provider": name, "simulated": False, "external": False, "label": f"unknown provider {name}"}
    config = provider_config(name)
    model = model or config.model or provider.default_model
    label = "Simulated AI (no model runs)" if provider.simulated else f"{provider.label} {model}".strip()
    return {"provider": name, "model": model, "simulated": provider.simulated, "external": provider.is_external(config), "label": label}


def local_models() -> dict:
    """What Ollama has downloaded and whether this machine's memory could hold each model."""
    memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9
    out: dict = {"cores": os.cpu_count(), "memory_gb": round(memory, 1), "models": [], "error": ""}
    config = provider_config("ollama")
    if not config.enabled:
        out["error"] = "Ollama is disabled."
        return out
    try:
        models = PROVIDERS["ollama"].installed(config)  # type: ignore[attr-defined]
    except ProviderError as exc:
        out["error"] = str(exc)[:200]
        return out
    # Weights plus about 30% for context and runtime. An estimate, and this host is assumed to be where Ollama runs.
    out["models"] = [{**m, "needs_gb": round(m["gb"] * 1.3 + 0.3, 1), "fits": m["gb"] * 1.3 + 0.3 < memory} for m in models]
    return out
