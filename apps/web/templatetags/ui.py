from django import template

register = template.Library()


@register.filter
def label(value: str) -> str:
    return str(value).replace("_", " ").capitalize()
