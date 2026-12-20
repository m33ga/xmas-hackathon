"""From the lines of a whole issue to the lines of one act, without page furniture.

An act starts at its bold title line (`195 CODUL PENAL`) and runs until the next issuer heading of the
issue (`Acte ale ...`) or the end of the issue. Running headers, page numbers, footnotes in small type
and the signature block are removed; the signature may sit in the middle of the reading order, at the
bottom of one column while the other column still holds text of the act.
"""

import re
from collections import Counter
from collections.abc import Sequence

from coliziune.extract import Line

_DATE = r"\d{1,2}\s+\w+\s+\d{4}"
_PART = r"PARTEA\s+(?:I{1,3}|a\s+[IVX]+-a)"
_ISSUE = r"Nr\.\s*\d+(?:-\d+)?\s*\(\d+(?:-\d+)?\)"
_RUNNING_HEADER_RES = (
    re.compile(r"^(?:Nr\.\s*)?\d+(?:-\d+)?\s*\(\d+(?:-\d+)?\)\s*\d{1,2}\s+\w+\s+\d{4}$"),
    re.compile(r"^\d{1,2}\s+\w+\s+\d{4}\s+Nr\.\s*\d+(?:-\d+)?(?:\s*\(\d+(?:-\d+)?\))?$"),
    re.compile(r"^\(\d+(?:-\d+)?\)$"),
    re.compile(r"^\d{1,3}$"),
    re.compile(r"^(?:\d{1,3}\s+)?monitorul\.gov\.md(?:\s+\d{1,3})?$"),
    re.compile(rf"^(?:{_DATE}\s+)?{_PART}(?:\s+{_DATE})?(?:\s+{_ISSUE})?$"),
    re.compile(rf"^{_ISSUE}\s+{_PART}\s+{_DATE}$"),
)
"""Running headers and page numbers. Since 2021 each page also prints `6 monitorul.gov.md` and the part of the
issue, `PARTEA I`, which the reading order may place in the middle of a sentence."""
_SIGNATURE_RES = (
    re.compile(r"^(?:VICE)?PRE[ŞȘ]EDINTELE\b"),
    re.compile(r"^Nr\.\s*[\w-]+\.\s*Chi[şș]in[ăa]u,"),
    re.compile(r"^[A-ZĂÎÂŞȘŢȚ][a-zăîâşșţț]+\s+[A-ZĂÎÂŞȘŢȚ]{3,}$"),
)
_ISSUER_HEADING_RE = re.compile(r"^Acte ale\b")
FOOTNOTE_RATIO = 0.8
"""A line in type smaller than this share of the body size is a footnote."""


def body_size(lines: Sequence[Line]) -> float:
    """The font size most of the text is set in."""
    sizes: Counter[float] = Counter()
    for line in lines:
        sizes[line.size] += len(line.text)
    return sizes.most_common(1)[0][0] if sizes else 0.0


def act_lines(lines: Sequence[Line], title: str) -> list[Line]:
    """The lines of the act whose bold title line is `title`, up to the next issuer heading."""
    start = next((i for i, line in enumerate(lines) if line.bold and line.text.strip() == title), None)
    if start is None:
        raise ValueError(f"act title {title!r} not found")
    end = next(
        (
            i
            for i in range(start + 1, len(lines))
            if lines[i].bold and _ISSUER_HEADING_RE.match(lines[i].text)
        ),
        len(lines),
    )
    return list(lines[start:end])


def is_furniture(line: Line, body: float) -> bool:
    """A running header, a page number, a footnote or a line of the signature block."""
    text = line.text.strip()
    if not text:
        return True
    if body and line.size and line.size < FOOTNOTE_RATIO * body:
        return True
    if any(pattern.match(text) for pattern in _RUNNING_HEADER_RES):
        return True
    return line.bold and any(pattern.match(text) for pattern in _SIGNATURE_RES)


def clean(lines: Sequence[Line]) -> list[Line]:
    """`lines` without page furniture."""
    body = body_size(lines)
    return [line for line in lines if not is_furniture(line, body)]
