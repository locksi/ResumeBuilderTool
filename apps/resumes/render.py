"""PDF, DOCX, text, Markdown and JSON renderers plus post-export validation."""

import io
import re

import pdfplumber
from django.template.loader import render_to_string
from docx import Document as Docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Mm, Pt, RGBColor
from weasyprint import HTML

from .schema import ResumeContent
from .templates_catalog import FONT_STACKS, TEMPLATES

FORMATS = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
    "json": "application/json",
}


def _refuse_fetch(url, *args, **kwargs):
    raise ValueError("External resources are disabled for document rendering")


def _layout(template: str, settings: dict) -> dict:
    spec = TEMPLATES[template]
    return {
        **settings,
        "font_stack": FONT_STACKS[settings.get("font") or spec["font"]],  # type: ignore[index]
        "font_name": settings.get("font") or spec["font"],  # type: ignore[index]
        "accent": settings.get("accent") or spec["accent"],  # type: ignore[index]
        "heading": spec["heading"],  # type: ignore[index]
        "center": spec.get("center", False),
        "css_page_size": "letter" if settings["page_size"] == "Letter" else "A4",
    }


def render_html(content: ResumeContent, template: str, settings: dict) -> str:
    return render_to_string("documents/resume.html", {"r": content, "layout": _layout(template, settings)})


def html_to_pdf(html: str) -> bytes:
    return HTML(string=html, url_fetcher=_refuse_fetch).write_pdf()


def render_docx(content: ResumeContent, template: str, settings: dict) -> bytes:
    layout = _layout(template, settings)
    document = Docx()
    section = document.sections[0]
    section.page_width, section.page_height = (Mm(215.9), Mm(279.4)) if layout["page_size"] == "Letter" else (Mm(210), Mm(297))
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(section, side, Mm(layout["margin_mm"]))
    colour = RGBColor.from_string(layout["accent"][1:].upper())
    for name in ("Normal", "Heading 1", "Heading 2", "Title", "List Bullet"):
        style = document.styles[name]
        style.font.name = layout["font_name"]
        if name.startswith(("Heading", "Title")):
            style.font.color.rgb = colour
    normal = document.styles["Normal"]
    normal.font.size = Pt(layout["font_size"])
    normal.paragraph_format.line_spacing = layout["line_spacing"]
    normal.paragraph_format.space_after = Pt(2)
    document.styles["Heading 1"].font.size = Pt(layout["font_size"] + 2)
    document.styles["Heading 2"].font.size = Pt(layout["font_size"] + 0.5)

    def para(text, style=None, bold=False, centre=layout["center"]):
        p = document.add_paragraph(style=style)
        p.add_run(text).bold = bold
        if centre:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        return p

    h = content.header
    para(h.name, "Title")
    if h.headline:
        para(h.headline, bold=True)
    para(" | ".join(p for p in (h.email, h.phone, h.location) if p))
    if h.links:
        para(" | ".join(h.links))
    for part in content.sections:
        document.add_heading(part.title, level=1)
        if part.text:
            para(part.text, centre=False)
        if part.keywords:
            para(", ".join(part.keywords), centre=False)
        for item in part.items:
            document.add_heading(" — ".join(p for p in (item.title, item.subtitle) if p), level=2)
            meta = " | ".join(p for p in (item.dates, item.location) if p)
            if meta:
                para(meta, centre=False)
            for bullet in item.bullets:
                document.add_paragraph(bullet, style="List Bullet")
    core = document.core_properties
    core.author, core.title, core.comments, core.last_modified_by = h.name, f"{h.name} resume", "", h.name
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def render_markdown(content: ResumeContent) -> str:
    h = content.header
    lines = [f"# {h.name}"]
    if h.headline:
        lines.append(f"**{h.headline}**")
    lines.append(" | ".join(p for p in (h.email, h.phone, h.location, *h.links) if p))
    for section in content.sections:
        lines += ["", f"## {section.title}"]
        if section.text:
            lines.append(section.text)
        if section.keywords:
            lines.append(", ".join(section.keywords))
        for item in section.items:
            lines += ["", "### " + " — ".join(p for p in (item.title, item.subtitle) if p)]
            meta = " | ".join(p for p in (item.dates, item.location) if p)
            if meta:
                lines.append(f"*{meta}*")
            lines += [f"- {b}" for b in item.bullets]
    return "\n".join(lines) + "\n"


def render(content: ResumeContent, fmt: str, template: str, settings: dict) -> bytes:
    if fmt == "pdf":
        return html_to_pdf(render_html(content, template, settings))
    if fmt == "docx":
        return render_docx(content, template, settings)
    if fmt == "txt":
        return content.plain_text().encode()
    if fmt == "md":
        return render_markdown(content).encode()
    if fmt == "json":
        return content.model_dump_json(indent=2).encode()
    raise ValueError(f"Unknown format {fmt}")


def normalise(text: str) -> str:
    """Compare extracted and source text ignoring line wrapping, case and ligatures."""
    for ligature, plain in (("ﬁ", "fi"), ("ﬂ", "fl"), ("ﬀ", "ff"), ("ﬃ", "ffi")):
        text = text.replace(ligature, plain)
    return re.sub(r"[\s\-–—•|]+", "", text).lower()


def expected_strings(content: ResumeContent) -> list[str]:
    values = [content.header.name, content.header.email, content.header.phone]
    for section in content.sections:
        values += [section.title, section.text, *section.keywords]
        for item in section.items:
            values += [item.title, item.subtitle, item.start, item.end, *item.bullets]
    return [v for v in values if v]


def validate_export(content: ResumeContent, fmt: str, data: bytes) -> dict:
    """Re-read the exported file and confirm nothing is missing or out of order."""
    pages, blank = None, []
    if fmt == "pdf":
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            texts = [p.extract_text() or "" for p in pdf.pages]
        pages, blank = len(texts), [i + 1 for i, t in enumerate(texts) if not t.strip()]
        text = "\n".join(texts)
    elif fmt == "docx":
        from apps.documents.files import docx_text

        text = docx_text(data)
    else:
        text = data.decode()
    haystack = normalise(text)
    if fmt == "json":
        import json

        haystack = normalise(json.dumps(json.loads(text), ensure_ascii=False))
    missing = [v for v in expected_strings(content) if normalise(v) not in haystack]
    position, out_of_order = -1, []
    for section in content.sections:
        found = haystack.find(normalise(section.title), position + 1)
        if found < 0:
            out_of_order.append(section.title)
        else:
            position = found
    return {
        "ok": not missing and not blank and not out_of_order,
        "missing": missing,
        "out_of_order": out_of_order,
        "pages": pages,
        "blank_pages": blank,
    }


def fit_to_pages(content: ResumeContent, template: str, settings: dict) -> tuple[ResumeContent, list[str]]:
    """Trim the oldest, least essential bullets until the PDF fits max_pages (0 = automatic)."""
    limit = int(settings.get("max_pages") or 0)
    content = content.model_copy(deep=True)
    removed: list[str] = []
    if not limit:
        return content, removed
    for _ in range(60):
        data = render(content, "pdf", template, settings)
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if len(pdf.pages) <= limit:
                break
        items = [i for s in content.sections if s.type in ("experience", "projects") for i in s.items]
        longest = max((len(i.bullets) for i in items), default=0)
        if longest <= 1:
            removed.append("Could not reach the page limit without removing whole roles")
            break
        target = [i for i in items if len(i.bullets) == longest][-1]
        removed.append(target.bullets.pop())
    return content, removed
