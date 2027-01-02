"""AI provider configuration, connection testing and usage."""

from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Avg, Count, Q, Sum
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.accounts.services import encrypt
from apps.ai_engine import config, gateway
from apps.ai_engine.models import AIRequest, ProviderSetting, TaskRoute
from apps.ai_engine.providers import PROVIDERS
from apps.core import audit
from apps.core.models import SystemSetting

from .common import candidates_for, rate_limited


def _price(value: str) -> Decimal | None:
    if not value.strip():
        return None
    number = Decimal(value.strip())
    if not 0 <= number <= 100000:
        raise InvalidOperation
    return number


def _save_provider(request, name: str) -> None:
    base_url = request.POST.get("base_url", "").strip()
    if base_url:
        parsed = urlparse(base_url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username:
            raise ValueError("The base URL must be an http(s) address without credentials.")
    record = ProviderSetting.objects.filter(name=name).first() or ProviderSetting(name=name)
    previous_url = record.base_url
    record.base_url = base_url[:300]
    record.default_model = request.POST.get("default_model", "").strip()[:120]
    record.enabled = bool(request.POST.get("enabled"))
    record.input_price, record.output_price = _price(request.POST.get("input_price", "")), _price(request.POST.get("output_price", ""))
    key = request.POST.get("api_key", "").strip()
    if key:
        record.api_key_encrypted = encrypt(key)
    elif request.POST.get("clear_key") or (previous_url != record.base_url and record.api_key_encrypted):
        record.api_key_encrypted = ""  # never send a stored key to a new address
    record.last_check, record.last_check_at = {}, None
    record.save()
    audit.record("ai.provider_saved", actor=request.user, provider=name, base_url=record.base_url, key_changed=bool(key))


def _save_route(request) -> None:
    task = request.POST.get("task")
    if task not in config.TASKS:
        raise ValueError("Unknown task.")
    provider = request.POST.get("provider", "")
    fallback = request.POST.get("fallback_provider", "")
    if provider and provider not in PROVIDERS or fallback and fallback not in PROVIDERS:
        raise ValueError("Unknown provider.")
    if task == "embeddings" and {provider, fallback} & {"mock", "anthropic"}:
        raise ValueError("That provider offers no embeddings.")
    if not provider:
        TaskRoute.objects.filter(task=task).delete()  # back to the server default
    else:
        TaskRoute.objects.update_or_create(
            task=task,
            defaults={
                "provider": provider,
                "model": request.POST.get("model", "").strip()[:120],
                "fallback_provider": fallback,
                "fallback_model": request.POST.get("fallback_model", "").strip()[:120],
            },
        )
    audit.record("ai.route_saved", actor=request.user, task=task, provider=provider, fallback=fallback)


def _save_budgets(request) -> None:
    values: dict[str, object] = {}
    for key in ("daily", "monthly", "candidate_daily"):
        number = _price(request.POST.get(key, ""))
        if number is None:
            raise ValueError("Every budget needs a value; 0 blocks paid requests.")
        values[key] = str(number)
    values["requests_per_minute"] = max(0, int(request.POST.get("requests_per_minute") or 0))
    SystemSetting.objects.update_or_create(key=config.BUDGET_KEY, defaults={"value": values})
    audit.record("ai.budgets_saved", actor=request.user, **values)


@login_required
def ai_settings(request):
    operator = request.user.is_staff
    if request.method == "POST":
        if not operator:
            raise PermissionDenied("Only a server operator can change AI settings")
        action, name = request.POST.get("action"), request.POST.get("provider_name", "")
        try:
            if action == "provider" and name in PROVIDERS:
                _save_provider(request, name)
                messages.success(request, f"Saved {PROVIDERS[name].label}.")
            elif action == "test" and name in PROVIDERS:
                if rate_limited(f"ai-test:{request.user.pk}", 20):
                    raise ValueError("Too many connection tests; wait a few minutes.")
                result = gateway.test_connection(name, request.POST.get("model", "").strip())
                record = ProviderSetting.objects.get_or_create(name=name)[0]
                record.last_check, record.last_check_at = result, timezone.now()
                record.save(update_fields=["last_check", "last_check_at", "updated_at"])
            elif action == "route":
                _save_route(request)
                messages.success(request, "Routing saved.")
            elif action == "budgets":
                _save_budgets(request)
                messages.success(request, "Limits saved.")
        except (ValueError, InvalidOperation) as exc:
            messages.error(request, str(exc) or "That value is not a number.")
        return redirect("ai_settings")

    providers = []
    for name, provider in PROVIDERS.items():
        effective = config.provider_config(name)
        saved = ProviderSetting.objects.filter(name=name).first()
        providers.append(
            {
                "name": name,
                "label": provider.label,
                "simulated": provider.simulated,
                "configured": provider.configured(effective),
                "enabled": effective.enabled,
                "external": provider.is_external(effective),
                "has_key": bool(effective.api_key),
                "saved": saved,
                "model": effective.model or provider.default_model,
                "base_url": effective.base_url,
            }
        )
    routes = []
    for task, description in config.TASKS.items():
        routes.append(
            {
                "task": task,
                "description": description,
                "saved": TaskRoute.objects.filter(task=task).first(),
                "active": config.describe(task),
            }
        )
    rows = AIRequest.objects.filter(created_at__gte=timezone.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0))
    if not operator:
        rows = rows.filter(candidate__in=candidates_for(request))
    usage = (
        rows.values("task", "provider", "model")
        .annotate(
            requests=Count("id"),
            failures=Count("id", filter=Q(status="error")),
            tokens_in=Sum("input_tokens"),
            tokens_out=Sum("output_tokens"),
            cost=Sum("cost_usd"),
            latency=Avg("latency_ms", filter=Q(status="ok")),
        )
        .order_by("task", "provider")
    )
    return render(
        request,
        "web/ai_settings.html",
        {
            "operator": operator,
            "providers": providers,
            "routes": routes,
            "usage": usage,
            "local": config.local_models() if operator else None,
            "budgets": config.budgets(),
            "names": [(n, p.label) for n, p in PROVIDERS.items()],
        },
    )
