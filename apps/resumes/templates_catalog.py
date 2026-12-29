"""Eight templates expressed as data. All are single column with real text for reliable extraction."""

DEFAULT_ORDER = ["summary", "skills", "experience", "projects", "education", "certifications", "languages", "custom"]

TEMPLATES = {
    "ats_standard": {"name": "ATS Standard", "font": "Arial", "accent": "#000000", "heading": "caps", "order": DEFAULT_ORDER},
    "classic": {
        "name": "Professional Classic",
        "font": "Times New Roman",
        "accent": "#1a1a1a",
        "heading": "rule",
        "order": DEFAULT_ORDER,
        "center": True,
    },
    "executive": {
        "name": "Executive",
        "font": "Georgia",
        "accent": "#14365c",
        "heading": "rule",
        "order": ["summary", "experience", "skills", "education", "certifications", "projects", "languages", "custom"],
    },
    "technical": {
        "name": "Technical and Engineering",
        "font": "Arial",
        "accent": "#0b5563",
        "heading": "bar",
        "order": ["summary", "skills", "experience", "projects", "certifications", "education", "languages", "custom"],
    },
    "entry_level": {
        "name": "Entry Level",
        "font": "Carlito",
        "accent": "#1f4e79",
        "heading": "rule",
        "order": ["summary", "education", "skills", "projects", "experience", "certifications", "languages", "custom"],
    },
    "academic": {
        "name": "Academic CV",
        "font": "Times New Roman",
        "accent": "#000000",
        "heading": "rule",
        "order": ["summary", "education", "experience", "projects", "certifications", "skills", "languages", "custom"],
    },
    "military": {
        "name": "Military-to-Civilian Transition",
        "font": "Arial",
        "accent": "#3b4a2f",
        "heading": "caps",
        "order": ["summary", "skills", "experience", "certifications", "education", "languages", "projects", "custom"],
    },
    "modern": {"name": "Modern Minimalist", "font": "Carlito", "accent": "#2f5d50", "heading": "plain", "order": DEFAULT_ORDER},
}

FONTS = ["Arial", "Times New Roman", "Calibri", "Carlito", "Georgia", "Garamond", "Liberation Sans", "Liberation Serif"]
FONT_STACKS = {
    "Arial": '"Arial", "Liberation Sans", sans-serif',
    "Calibri": '"Calibri", "Carlito", "Liberation Sans", sans-serif',
    "Carlito": '"Carlito", "Calibri", "Liberation Sans", sans-serif',
    "Times New Roman": '"Times New Roman", "Liberation Serif", serif',
    "Georgia": '"Georgia", "Liberation Serif", serif',
    "Garamond": '"EB Garamond", "Garamond", "Liberation Serif", serif',
    "Liberation Sans": '"Liberation Sans", sans-serif',
    "Liberation Serif": '"Liberation Serif", serif',
}
PAGE_SIZES = ["A4", "Letter"]
NORTH_AMERICA = {"US", "CA"}


def default_settings(country: str = "") -> dict:
    return {
        "font": "",
        "font_size": 10.5,
        "margin_mm": 18,
        "line_spacing": 1.25,
        "page_size": "Letter" if country in NORTH_AMERICA else "A4",
        "accent": "",
        "max_pages": 0,
    }


def clean_settings(data: dict) -> dict:
    """Clamp user-supplied layout settings so they cannot inject CSS."""
    out = default_settings()
    if data.get("font") in FONTS:
        out["font"] = data["font"]
    if data.get("page_size") in PAGE_SIZES:
        out["page_size"] = data["page_size"]
    accent = str(data.get("accent", ""))
    if len(accent) == 7 and accent[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in accent[1:]):
        out["accent"] = accent
    for key, low, high in (("font_size", 9.0, 13.0), ("margin_mm", 10, 30), ("line_spacing", 1.0, 1.8), ("max_pages", 0, 3)):
        try:
            out[key] = type(out[key])(min(max(float(data.get(key, out[key])), low), high))
        except (TypeError, ValueError):
            pass
    return out
