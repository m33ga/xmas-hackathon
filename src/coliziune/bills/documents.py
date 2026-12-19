"""Kinds of bill documents, and which one holds the best text of the bill.

The portal names documents by free text. Best text first: the adopted law, the final draft, the editable
draft ("format editabil", a Word file with a clean text layer), then the integral or base text, often a scan.
Translations into Russian are never used for the text.
"""

import re
from collections.abc import Sequence
from typing import Any, Literal

DocumentKind = Literal["integral", "editable", "opinion", "report", "other"]

_CYRILLIC_RE = re.compile(r"[\u0400-\u04ff]")
_TEXT_RANKS: list[tuple[re.Pattern[str], DocumentKind]] = [
    (re.compile(r"\bact normativ adoptat\b"), "integral"),
    (re.compile(r"\bproiect de act normativ final\b"), "integral"),
    (re.compile(r"\bformat editabil\b"), "editable"),
    (re.compile(r"\bversiune integral[ăa]\b|\btextul integral\b"), "integral"),
    (re.compile(r"\btextul de baz[ăa]\b"), "integral"),
]
_OPINION_RE = re.compile(r"^(?:aviz|avizul|avize|expertiza)\b")
_REPORT_RE = re.compile(r"^(?:raport|raportul|sinteza)\b")


def _normal(title: str) -> str:
    return re.sub(r"\s+", " ", title.replace("\xa0", " ")).strip().lower()


def text_rank(title: str) -> int | None:
    """0 for the best text document, higher for worse ones; None when it is not the bill's text."""
    text = _normal(title)
    if _CYRILLIC_RE.search(text):
        return None
    head = text.split(" - ")[0]
    for rank, (pattern, _) in enumerate(_TEXT_RANKS):
        if pattern.search(head):
            return rank
    return None


def document_kind(title: str) -> DocumentKind:
    """The `bill_document.kind` for a document title."""
    rank = text_rank(title)
    if rank is not None:
        return _TEXT_RANKS[rank][1]
    head = _normal(title).split(" - ")[0]
    if _OPINION_RE.search(head):
        return "opinion"
    if _REPORT_RE.search(head):
        return "report"
    return "other"


def best_text_document(documents: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    """The document to take the bill's text from (portal `Documents` entries), or None.

    Among documents of the same rank, the last one listed wins: the portal lists them in filing order.
    """
    ranked = [
        (rank, index, doc)
        for index, doc in enumerate(documents)
        if (rank := text_rank(doc["Title"])) is not None
    ]
    if not ranked:
        return None
    return min(ranked, key=lambda item: (item[0], -item[1]))[2]
