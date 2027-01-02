"""Validation and text extraction for untrusted uploads."""

import io
import re
import shlex
import subprocess
import tempfile
import zipfile

import pdfplumber
import pypdfium2
import pytesseract
from django.conf import settings
from docx import Document as Docx
from docx.table import Table
from docx.text.paragraph import Paragraph
from PIL import Image

MAX_PAGES = 20
MAX_PIXELS = 40_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS

TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
    "md": "text/markdown",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
}


class InvalidDocument(ValueError):
    pass


def validate_upload(name: str, data: bytes) -> tuple[str, str]:
    """Return (extension, mime). The content must match the extension."""
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if extension not in TYPES:
        raise InvalidDocument("Unsupported file type. Use PDF, DOCX, TXT, MD, PNG or JPEG.")
    if not data:
        raise InvalidDocument("The file is empty.")
    if len(data) > settings.MAX_UPLOAD_BYTES:
        raise InvalidDocument("The file exceeds the upload size limit.")
    magic = {"pdf": b"%PDF-", "docx": b"PK\x03\x04", "png": b"\x89PNG", "jpg": b"\xff\xd8\xff", "jpeg": b"\xff\xd8\xff"}
    if extension in magic and not data.startswith(magic[extension]):
        raise InvalidDocument("File content does not match its extension.")
    if extension in ("txt", "md"):
        if b"\x00" in data:
            raise InvalidDocument("Text files must not contain binary data.")
    if extension == "docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if "word/document.xml" not in archive.namelist():
                    raise InvalidDocument("Not a Word document.")
                if sum(i.file_size for i in archive.infolist()) > 60 * 1024 * 1024:
                    raise InvalidDocument("Document expands to an unsafe size.")
                if any(n.lower().endswith("vbaproject.bin") for n in archive.namelist()):
                    raise InvalidDocument("Documents with macros are not accepted.")
        except zipfile.BadZipFile as exc:
            raise InvalidDocument("Corrupt DOCX file.") from exc
    return extension, TYPES[extension]


def scan_for_malware(data: bytes) -> str:
    """Optional ClamAV hook (e.g. CLAMAV_COMMAND=clamdscan --no-summary)."""
    if not settings.CLAMAV_COMMAND:
        return "not_scanned"
    with tempfile.NamedTemporaryFile() as handle:
        handle.write(data)
        handle.flush()
        result = subprocess.run(  # noqa: S603 - command comes from server configuration
            [*shlex.split(settings.CLAMAV_COMMAND), handle.name], capture_output=True, timeout=120
        )
    if result.returncode != 0:
        raise InvalidDocument("The file failed the malware scan or the scanner was unavailable.")
    return "clean"


def _ocr(image: Image.Image) -> str:
    return pytesseract.image_to_string(image, timeout=60)


def docx_text(data: bytes) -> str:
    """Body paragraphs and table cells in document order, plus headers and footers."""
    document = Docx(io.BytesIO(data))
    lines: list[str] = []
    for section in document.sections:
        lines += [p.text for p in section.header.paragraphs if p.text]
    for child in document.element.body.iterchildren():
        if child.tag.endswith("}p"):
            paragraph = Paragraph(child, document)
            style = (paragraph.style.name or "") if paragraph.style is not None else ""
            prefix = "• " if style.startswith("List") and paragraph.text else ""
            lines.append(prefix + paragraph.text)
        elif child.tag.endswith("}tbl"):
            for row in Table(child, document).rows:
                cells = list(dict.fromkeys(cell.text for cell in row.cells))
                lines.append("   ".join(c for c in cells if c))  # three spaces: the parser reads it as a column break
    for section in document.sections:
        lines += [p.text for p in section.footer.paragraphs if p.text]
    return "\n".join(lines)


GUTTER = 7  # points; wider than a space between words, narrower than the gap between two columns
CONTINUES = re.compile(r"(?:[,;/&—–-]|\b(?:and|or|of|in|the|a|an|to|for|with|at|by|from|on))$", re.I)
BULLET_START = re.compile(r"^(?:[•▪‣◦●*·–-]|\d{1,2}[.)])(?:\s|$)")


def _rows(words: list[dict]) -> list[list[dict]]:
    """Words grouped into printed lines."""
    rows: list[list[dict]] = []
    for word in sorted(words, key=lambda w: (round(w["bottom"]), w["x0"])):
        if rows and abs(rows[-1][-1]["bottom"] - word["bottom"]) < 3:
            rows[-1].append(word)
        else:
            rows.append([word])
    return [sorted(row, key=lambda w: w["x0"]) for row in rows]


def _gutter(words: list[dict], width: float) -> tuple[float, float] | None:
    """(x, top) of a vertical gap that separates two columns of text, if the page has one."""
    rows, best = _rows(words), None
    for step in range(50, 143):
        x = width * step / 200
        top, left, right = 0.0, 0, 0
        for row in rows:
            before = [w for w in row if (w["x0"] + w["x1"]) / 2 < x]
            after = [w for w in row if (w["x0"] + w["x1"]) / 2 >= x]
            edge = max((w["x1"] for w in before), default=0)
            if edge > x or (after and min(w["x0"] for w in after) < x) or (before and after and after[0]["x0"] - edge < GUTTER):
                top, left, right = max(w["bottom"] for w in row), 0, 0  # this line runs across the gap
                continue
            left += bool(before)
            right += bool(after)
        if min(left, right) < 6:
            continue
        body = [w for w in words if w["top"] >= top]
        side = [w for w in body if w["x1"] <= x]
        starts: dict[int, int] = {}
        for row in rows:
            if first := next((w for w in row if w["x0"] >= x and w["top"] >= top), None):
                starts[round(first["x0"] / 4)] = starts.get(round(first["x0"] / 4), 0) + 1
        if min(len(side), len(body) - len(side)) < 0.1 * len(body) or max(starts.values()) < 5:
            continue
        if best is None or top < best[1]:
            best = (x, top)
    return best


def _block_text(region) -> str:
    """Text of one column, with lines that only broke because the column ended joined again."""
    lines = region.extract_text_lines(return_chars=False)
    if not lines:
        return ""
    edge = max(line["x1"] for line in lines)
    out = [lines[0]["text"]]
    for before, line in zip(lines, lines[1:], strict=False):
        height = before["bottom"] - before["top"]
        first = line["text"].split()[0]
        per_letter = (line["x1"] - line["x0"]) / max(len(line["text"]), 1)
        full = before["x1"] + per_letter * (len(first) + 1) > edge
        same_style = abs((line["bottom"] - line["top"]) - height) < 0.15 * height and line["top"] - before["bottom"] < 0.7 * height
        flows = line["text"][0].islower() or CONTINUES.search(before["text"]) or len(before["text"].split()) >= 3
        if full and same_style and flows and not BULLET_START.match(line["text"]):
            out[-1] += " " + line["text"]
        else:
            out.append(line["text"])
    return "\n".join(out)


def _page_text(page) -> str:
    split = _gutter(page.extract_words(), page.width)
    if split is None or split[1] > page.height * 0.4:
        return _block_text(page)
    x, top = split
    boxes = [(0, 0, page.width, top), (0, top, x, page.height), (x, top, page.width, page.height)]
    return "\n".join(_block_text(page.crop(box)) for box in boxes if box[3] > box[1])


def extract_text(extension: str, data: bytes) -> tuple[str, bool]:
    """Return (text, ocr_used)."""
    try:
        if extension in ("txt", "md"):
            return data.decode("utf-8", errors="replace"), False
        if extension == "docx":
            return docx_text(data), False
        if extension in ("png", "jpg", "jpeg"):
            return _ocr(Image.open(io.BytesIO(data), formats=("PNG", "JPEG"))), True
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if len(pdf.pages) > MAX_PAGES:
                raise InvalidDocument(f"PDF has more than {MAX_PAGES} pages.")
            pages = [_page_text(page) for page in pdf.pages]
        if all(len(p.strip()) >= 30 for p in pages):
            return "\n".join(pages), False
        rendered = pypdfium2.PdfDocument(data)
        used = False
        for index, text in enumerate(pages):
            if len(text.strip()) < 30:
                pages[index] = _ocr(rendered[index].render(scale=300 / 72).to_pil())
                used = True
        return "\n".join(pages), used
    except InvalidDocument:
        raise
    except Exception as exc:
        raise InvalidDocument(f"The document could not be read ({type(exc).__name__}).") from exc
