from django import template

register = template.Library()


@register.filter
def label(value: str) -> str:
    return str(value).replace("_", " ").capitalize()


@register.filter
def ai_source(meta) -> str:
    """One honest line about where AI-assisted text came from. Empty when no AI was involved."""
    if not meta or not meta.get("provider"):
        return ""
    if meta.get("simulated", meta["provider"] == "mock"):
        return "Simulated AI: no model ran"
    return f"Written with AI: {meta['provider']} {meta.get('model', '')}".strip()
