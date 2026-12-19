"""Text of a bill document: the PDF text layer with superscripts restored, or OCR for scans.

The portal's PDFs set superscripts as small digits in the text layer, so art. 190¹ reads "1901" and
alin. (2¹) reads "(21)". A digit much smaller than the body text, on the baseline of a body-size character
it follows, is written back as a superscript. Page numbers on their own line are dropped.
"""

import io
import logging
import shutil
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import pdfplumber
from pdfplumber.utils import extract_text

log = logging.getLogger(__name__)

SUPERSCRIPT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_SUPERSCRIPT_CHARS = frozenset("⁰¹²³⁴⁵⁶⁷⁸⁹")
_CEDILLA = str.maketrans("şţŞŢ", "șțȘȚ")
MIN_CHARS_PER_PAGE = 200
"""A PDF with fewer characters than this per page, on average, is taken to be a scan."""


class NoText(Exception):
    """No text could be read from the document; the message says why."""


def document_text(data: bytes, media_type: str) -> tuple[str, str]:
    """(text, method), method being `pdf` or `ocr`. Raises NoText when neither works."""
    if not media_type.endswith("pdf") and not data.startswith(b"%PDF"):
        raise NoText(f"not a PDF: {media_type}")
    try:
        return pdf_text(data), "pdf"
    except NoText:
        if shutil.which("tesseract") is None:
            raise NoText("scanned PDF and tesseract is not installed for OCR") from None
    return ocr_text(data), "ocr"


def pdf_text(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        pages = list(pdf.pages)
        chars = [c for page in pages for c in page.chars]
        if len(chars) < MIN_CHARS_PER_PAGE * max(1, len(pages)):
            raise NoText("no text layer")
        body = Counter(round(c["size"]) for c in chars).most_common(1)[0][0]
        texts = [_page_text(page.chars, body) for page in pages]
    return normalise("\n".join(texts))


def _page_text(chars: list[dict[str, Any]], body: float) -> str:
    fixed: list[dict[str, Any]] = []
    for char in chars:
        prev = fixed[-1] if fixed else None
        if prev is not None and _is_superscript(char, prev, body):
            char = {**char, "text": char["text"].translate(SUPERSCRIPT)}
        fixed.append(char)
    return extract_text(fixed, x_tolerance=1.5, y_tolerance=3)


def _is_superscript(char: dict[str, Any], prev: dict[str, Any], body: float) -> bool:
    if not char["text"].isdigit() or char["size"] >= 0.8 * body:
        return False
    if abs(char["top"] - prev["top"]) > 1.5 or char["x0"] - prev["x1"] > 1.0:
        return False
    if prev["text"] in _SUPERSCRIPT_CHARS:
        return True  # a superscript of several digits, 134²¹
    return prev["size"] >= 0.9 * body and (prev["text"].isalnum() or prev["text"] in "()")


def normalise(text: str) -> str:
    """ș and ț with comma below, one space between words, no page-number lines, no blank lines."""
    lines = []
    for raw in text.translate(_CEDILLA).splitlines():
        line = " ".join(raw.split())
        if not line or (line.isdigit() and len(line) <= 3):
            continue
        lines.append(line)
    return "\n".join(lines)


def ocr_text(data: bytes, language: str = "ron") -> str:
    """OCR every page with Tesseract (Romanian). Needs the `tesseract` binary on PATH."""
    import pypdfium2

    tesseract = shutil.which("tesseract")
    if tesseract is None:
        raise NoText("tesseract is not installed")
    texts = []
    pdf = pypdfium2.PdfDocument(data)
    with tempfile.TemporaryDirectory() as tmp:
        for index in range(len(pdf)):
            image = Path(tmp) / f"page-{index}.png"
            pdf[index].render(scale=300 / 72).to_pil().save(image)
            result = subprocess.run(
                [tesseract, str(image), "stdout", "-l", language],
                capture_output=True,
                check=False,
                timeout=300,
            )
            if result.returncode != 0:
                raise NoText(f"tesseract failed: {result.stderr.decode(errors='replace').strip()[:200]}")
            texts.append(result.stdout.decode("utf-8", errors="replace"))
    text = normalise("\n".join(texts))
    if not text:
        raise NoText("OCR found no text")
    return text
