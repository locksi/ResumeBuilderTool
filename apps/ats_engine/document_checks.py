"""Deterministic parsing and layout checks on a rendered or uploaded document."""

import io

import pdfplumber
from docx import Document as Docx

from apps.resumes.render import validate_export
from apps.resumes.schema import ResumeContent


def _issue(severity: str, code: str, message: str) -> dict:
    return {"severity": severity, "code": code, "message": message}


def _two_columns(page) -> bool:
    """A wide vertical gutter with several lines of text on both sides."""
    words = page.extract_words()
    if len(words) < 40:
        return False
    for split in (page.width * f / 100 for f in range(30, 71, 2)):
        if any(w["x0"] < split - 6 and w["x1"] > split + 6 for w in words):
            continue
        left = {round(w["top"]) for w in words if w["x1"] <= split}
        right = [w for w in words if w["x0"] >= split]
        starts = {}
        for w in right:
            starts[round(w["x0"] / 4)] = starts.get(round(w["x0"] / 4), 0) + 1
        if len(left) >= 8 and len({round(w["top"]) for w in right}) >= 8 and starts and max(starts.values()) >= 8:
            return True
    return False


def check_pdf(data: bytes) -> tuple[list[dict], str]:
    issues: list[dict] = []
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            texts = []
            for number, page in enumerate(pdf.pages, 1):
                text = page.extract_text() or ""
                texts.append(text)
                if not text.strip():
                    issues.append(_issue("critical" if page.images else "major", "no_text", f"Page {number} has no extractable text"))
                if page.images:
                    issues.append(_issue("minor", "images", f"Page {number} contains images; text inside them is not read"))
                if _two_columns(page):
                    issues.append(_issue("major", "columns", f"Page {number} looks multi-column; reading order may be wrong"))
                if page.find_tables():
                    issues.append(_issue("minor", "tables", f"Page {number} contains tables"))
                hidden = [
                    c
                    for c in page.chars
                    if c["text"].strip()
                    and (c["size"] < 4 or c.get("non_stroking_color") in ((1,), (1, 1, 1), [1], [1, 1, 1], (0, 0, 0, 0)))
                ]
                if len(hidden) > 5:
                    issues.append(_issue("critical", "hidden_text", f"Page {number} contains invisible or near-invisible text"))
                if any(c["x0"] < -1 or c["x1"] > page.width + 1 or c["bottom"] > page.height + 1 for c in page.chars):
                    issues.append(_issue("major", "clipped", f"Page {number} has text outside the page boundary"))
                if "\ufffd" in text or "(cid:" in text:
                    issues.append(_issue("major", "encoding", f"Page {number} has characters that do not extract"))
            if len(pdf.pages) > 3:
                issues.append(_issue("minor", "length", f"Resume is {len(pdf.pages)} pages"))
    except Exception:
        return [_issue("critical", "corrupt", "The PDF could not be opened")], ""
    if len(data) > 2 * 1024 * 1024:
        issues.append(_issue("minor", "size", "File is larger than 2 MB"))
    return issues, "\n".join(texts)


def check_docx(data: bytes) -> tuple[list[dict], str]:
    from apps.documents.files import docx_text

    try:
        document = Docx(io.BytesIO(data))
    except Exception:
        return [_issue("critical", "corrupt", "The DOCX could not be opened")], ""
    issues = []
    xml = document.element.body.xml
    if document.tables:
        issues.append(_issue("minor", "tables", "Document uses tables"))
    if "txbxContent" in xml:
        issues.append(_issue("major", "textboxes", "Document uses text boxes, which many parsers skip"))
    if "<w:drawing" in xml:
        issues.append(_issue("minor", "images", "Document contains images or shapes"))
    if "<w:cols " in xml and 'w:num="2"' in xml:
        issues.append(_issue("major", "columns", "Document uses a two-column layout"))
    if "<w:vanish/>" in xml or 'w:color w:val="FFFFFF"' in xml:
        issues.append(_issue("critical", "hidden_text", "Document contains hidden or white text"))
    if any(p.text.strip() for s in document.sections for p in s.header.paragraphs):
        issues.append(_issue("minor", "header_text", "Text in page headers may be ignored by parsers"))
    return issues, docx_text(data)


def parsing_score(issues: list[dict]) -> int:
    penalty = {"critical": 50, "major": 20, "minor": 5}
    return max(0, 100 - sum(penalty[i["severity"]] for i in issues))


def check_rendered(content: ResumeContent, data: bytes, fmt: str = "pdf") -> list[dict]:
    issues, _ = check_pdf(data) if fmt == "pdf" else check_docx(data)
    result = validate_export(content, fmt, data)
    if result["missing"]:
        issues.append(_issue("critical", "missing_text", f"{len(result['missing'])} items are missing from the extracted text"))
    if result["out_of_order"]:
        issues.append(_issue("major", "reading_order", "Sections extract out of order: " + ", ".join(result["out_of_order"])))
    return issues
