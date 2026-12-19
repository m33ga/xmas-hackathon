"""Column-aware text of a PDF, in reading order, with superscripts restored.

Monitorul issues are typeset in two columns. Plain extraction reads straight across the page and
interleaves the columns, so here each page is read as:

1. Words, after small digits on the baseline of a body-size character are turned back into superscripts
   (art. 134¹ is printed as "134" plus a small "1"; plain text reads "1341").
2. Rows: words grouped by their vertical position.
3. The gutter: the x near the middle of the page crossed by the fewest words. A page is two-column when
   the gutter is crossed by few words and both sides hold a fair share of them.
4. Reading order: a row with a word across the gutter is full-width (a centred title). Between full-width
   rows, the left column is read top to bottom, then the right one.

Text is kept as printed (ş, ţ with cedilla included); normalisation is a corpus stage.
"""

import io
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import pdfplumber
from pdfplumber.utils import extract_words

SUPERSCRIPT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_SUPERSCRIPT_CHARS = frozenset("⁰¹²³⁴⁵⁶⁷⁸⁹")
ROW_TOLERANCE = 3.0
"""Words whose tops differ by at most this many points are on the same row."""
GUTTER_SEARCH = 60
"""How far from the middle of the page the gutter is looked for, in points."""

FULL, LEFT, RIGHT = 0, 1, 2


@dataclass(frozen=True, slots=True)
class Line:
    page: int
    """1-based page number."""
    column: int
    """0 for a row across the page (or a one-column page), 1 for the left column, 2 for the right."""
    top: float
    text: str
    bold: bool = False
    """Most of the line is set in a bold font (headings: article captions, parts, chapters)."""
    size: float = 0.0
    """The most common font size in the line; footnotes are smaller than the body text."""


@dataclass(frozen=True, slots=True)
class PdfText:
    lines: tuple[Line, ...]
    pages: int
    empty_pages: tuple[int, ...]
    """Pages without a text layer (a scanned page, or a blank one)."""


def pdf_text(data: bytes, pages: Sequence[int] | None = None) -> PdfText:
    """Every line of the PDF in reading order; only the 1-based `pages` when given."""
    lines: list[Line] = []
    empty: list[int] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            if pages is not None and number not in pages:
                continue
            words = page_words(page.chars)
            if not words:
                empty.append(number)
                continue
            lines += reading_order(words, page.width, page=number)
        return PdfText(tuple(lines), len(pdf.pages), tuple(empty))


def page_texts(data: bytes) -> list[str]:
    """Plain text of every page, fast (pdfium) and not column-aware: for finding where an act is."""
    import pypdfium2

    pdf = pypdfium2.PdfDocument(data)
    try:
        return [pdf[i].get_textpage().get_text_range() for i in range(len(pdf))]
    finally:
        pdf.close()


def page_words(chars: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Words of one page, with superscript digits restored."""
    if not chars:
        return []
    body = Counter(round(c["size"], 1) for c in chars).most_common(1)[0][0]
    words = extract_words(mark_superscripts(chars, body), return_chars=True)
    for word in words:  # a word may mix fonts (a ţ from another font), so boldness is counted per char
        letters = word.pop("chars")
        word["bold"] = sum("Bold" in str(c.get("fontname", "")) for c in letters) * 2 > len(word["text"])
        word["size"] = Counter(round(c["size"], 1) for c in letters).most_common(1)[0][0]
    return words


def mark_superscripts(chars: Sequence[dict[str, Any]], body: float) -> list[dict[str, Any]]:
    """Small digits right after a body-size letter, digit or bracket, on its row, become superscripts."""
    fixed: list[dict[str, Any]] = []
    for char in chars:
        previous = fixed[-1] if fixed else None
        if previous is not None and _is_superscript(char, previous, body):
            char = {**char, "text": char["text"].translate(SUPERSCRIPT)}
        fixed.append(char)
    return fixed


def _is_superscript(char: dict[str, Any], previous: dict[str, Any], body: float) -> bool:
    if not char["text"].isdigit() or char["size"] >= 0.75 * body:
        return False
    if abs(char["top"] - previous["top"]) > 2.5 or char["x0"] - previous["x1"] > 1.0:
        return False
    if previous["text"] in _SUPERSCRIPT_CHARS:
        return True  # the next digit of a superscript, 245¹⁰
    return previous["size"] >= 0.9 * body and (previous["text"].isalnum() or previous["text"] in "()")


def rows(words: Iterable[dict[str, Any]], tolerance: float = ROW_TOLERANCE) -> list[list[dict[str, Any]]]:
    """Words grouped into rows, top to bottom, each row left to right."""
    grouped: list[tuple[float, list[dict[str, Any]]]] = []
    for word in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if grouped and abs(grouped[-1][0] - word["top"]) <= tolerance:
            grouped[-1][1].append(word)
        else:
            grouped.append((word["top"], [word]))
    return [sorted(row, key=lambda w: w["x0"]) for _, row in grouped]


def find_gutter(words: Sequence[dict[str, Any]], width: float) -> float | None:
    """The x between two columns, or None for a one-column page.

    Only words in the body size count: titles set larger (`202 L E G E`, a law's caption) run across the
    gutter, and a page holding several acts has several of them above its column blocks.
    """
    if not words:
        return None
    sizes = Counter(round(float(w.get("size", 0.0)), 1) for w in words)
    body = sizes.most_common(1)[0][0]
    words = [w for w in words if abs(round(float(w.get("size", 0.0)), 1) - body) <= 0.3] or list(words)
    middle = width / 2
    best: tuple[int, float, float] | None = None
    for x in range(int(middle - GUTTER_SEARCH), int(middle + GUTTER_SEARCH) + 1):
        crossing = sum(1 for w in words if w["x0"] < x < w["x1"])
        candidate = (crossing, abs(x - middle), float(x))
        if best is None or candidate < best:
            best = candidate
    assert best is not None
    crossing, _, gutter = best
    left = sum(1 for w in words if w["x1"] <= gutter)
    right = sum(1 for w in words if w["x0"] >= gutter)
    allowed = max(3, len(words) // 50)
    if crossing > allowed or min(left, right) < 0.2 * len(words):
        return None
    return gutter


def reading_order(words: Sequence[dict[str, Any]], width: float, page: int = 1) -> list[Line]:
    """Every line of one page, in reading order."""
    gutter = find_gutter(words, width)
    if gutter is None:
        return [_line(page, FULL, row) for row in rows(words)]
    ordered: list[Line] = []
    left: list[Line] = []
    right: list[Line] = []

    def flush() -> None:
        ordered.extend(left)
        ordered.extend(right)
        left.clear()
        right.clear()

    body = Counter(round(float(w.get("size", 0.0)), 1) for w in words).most_common(1)[0][0]
    for row in rows(words):
        # A row across the gutter, or a large bold title (`202 L E G E`, letter-spaced so that it may fall
        # on one side of the gutter), starts a new block: what the columns held so far comes first.
        if any(w["x0"] < gutter < w["x1"] for w in row) or _is_title(row, body):
            flush()
            ordered.append(_line(page, FULL, row))
            continue
        left_words = [w for w in row if w["x1"] <= gutter]
        right_words = [w for w in row if w["x0"] >= gutter]
        if left_words:
            left.append(_line(page, LEFT, left_words))
        if right_words:
            right.append(_line(page, RIGHT, right_words))
    flush()
    return ordered


TITLE_RATIO = 1.25
"""A bold row at least this much larger than the body text is a title."""


def _is_title(row: Sequence[dict[str, Any]], body: float) -> bool:
    return bool(body) and all(w.get("bold") and float(w.get("size", 0.0)) >= TITLE_RATIO * body for w in row)


def _line(page: int, column: int, words: Sequence[dict[str, Any]]) -> Line:
    text = " ".join(w["text"] for w in words)
    bold = sum(len(w["text"]) for w in words if w.get("bold"))
    sizes: Counter[float] = Counter()
    for w in words:
        sizes[float(w.get("size", 0.0))] += len(w["text"])
    size = sizes.most_common(1)[0][0]
    return Line(page, column, words[0]["top"], text, bold * 2 > len(text.replace(" ", "")), size)
