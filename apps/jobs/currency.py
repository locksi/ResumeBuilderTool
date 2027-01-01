"""Approximate currency conversion from a published daily table. With no table, nothing is converted."""

import datetime as dt

from django.utils import timezone

from apps.core.models import SystemSetting
from apps.core.net import safe_get

KEY = "fx_rates"
SOURCE_URL = "https://open.er-api.com/v6/latest/USD"
ATTRIBUTION = "Rates by Exchange Rate API (https://www.exchangerate-api.com)"
MAX_AGE_DAYS = 7


def refresh() -> dict:
    response = safe_get(SOURCE_URL, max_bytes=200_000)
    data = response.json()
    if response.status_code != 200 or data.get("result") != "success" or not data.get("rates", {}).get("JMD"):
        raise ValueError("The exchange rate service did not return a usable table")
    value = {"rates": data["rates"], "as_of": dt.datetime.fromtimestamp(data["time_last_update_unix"], dt.UTC).date().isoformat()}
    SystemSetting.objects.update_or_create(key=KEY, defaults={"value": value})
    return value


def table() -> dict | None:
    row = SystemSetting.objects.filter(key=KEY).first()
    if not row or (timezone.now().date() - dt.date.fromisoformat(row.value["as_of"])).days > MAX_AGE_DAYS:
        return None
    return row.value


def convert(amount: float, source: str, target: str, rates: dict | None = None) -> int | None:
    if source == target:
        return round(amount)
    rates = rates or table()
    if not rates or not rates["rates"].get(source) or not rates["rates"].get(target):
        return None
    return round(amount / rates["rates"][source] * rates["rates"][target])
