"""Parsers for monitorul.gov.md pages. Pure functions over HTML text, no network.

- Search results (`/ro/search?...&page=N`): one card per issue, with its number, date, access label,
  the parts that have their own PDF, and the contents as listed (parts, issuers, acts).
- PDF viewer (`/ro/monitorul/view/pdf/{id}[/part/{n}]`): the file name (`startDocument`) and the upload
  folder (`subfolder`) that make up the PDF address.
"""

import html
import re
from dataclasses import dataclass, field
from datetime import date

MONTHS = {
    "ianuarie": 1,
    "februarie": 2,
    "martie": 3,
    "aprilie": 4,
    "mai": 5,
    "iunie": 6,
    "iulie": 7,
    "august": 8,
    "septembrie": 9,
    "octombrie": 10,
    "noiembrie": 11,
    "decembrie": 12,
}

_CARD_RE = re.compile(r'<div class="card-header" id="heading(\d+)"')
_TITLE_RE = re.compile(r'rel-cont-item-title">\s*Monitorul Oficial Nr\.\s*([^<]+?)\s*<')
_DATE_RE = re.compile(r'rel-cont-item-date">\s*din\s*(\d{2})\.(\d{2})\.(\d{4})\s*<')
_ACCESS_RE = re.compile(r"rel-cont-item-access[^>]*>(?:\s*<[^>]+>)*\s*<span>([^<]*)</span>", re.S)
_INTRO_RE = re.compile(r'<div class="release-intro-text">(.*?)(?:<div class="release-see-more-btns|$)', re.S)
_BLOCK_BREAK_RE = re.compile(r"</?(?:p|div|h[1-6]|li|br)(?=[\s/>])[^>]*>", re.I)
_PART_HEADING_RE = re.compile(r"^PARTEA\s+([IVX]+)$")
_ENTRY_RE = re.compile(r"^(\d+)\.\s+(.+)$", re.S)
_ACT_REF_RE = re.compile(r"\(nr\.\s*([^,()]+),\s*(\d{1,2})\s+([a-zăîâșşțţ]+)\s+(\d{4})\)\s*$", re.I)
_VIEWER_DOC_RE = re.compile(r"startDocument\s*=\s*'([^']+\.pdf)'")
_VIEWER_FOLDER_RE = re.compile(r"subfolder=([A-Za-z]+\d{4})")
_ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6}


@dataclass(frozen=True, slots=True)
class ContentsEntry:
    """One act as listed in an issue's contents: `195. Codul penal ... (nr. 985-XV, 18 aprilie 2002)`."""

    part: int | None
    issuer: str | None
    number: int
    title: str
    act_number: str | None
    act_date: date | None

    def as_dict(self) -> dict[str, object]:
        return {
            "part": self.part,
            "issuer": self.issuer,
            "number": self.number,
            "title": self.title,
            "act_number": self.act_number,
            "act_date": self.act_date.isoformat() if self.act_date else None,
        }


@dataclass(frozen=True, slots=True)
class ListedIssue:
    """An issue as the search results list it."""

    id: int
    number: str
    published_on: date
    access: str | None
    parts: tuple[int, ...]
    contents: tuple[ContentsEntry, ...] = field(default_factory=tuple)

    def contents_json(self) -> list[dict[str, object]]:
        return [entry.as_dict() for entry in self.contents]


@dataclass(frozen=True, slots=True)
class PdfLocation:
    document: str
    folder: str


def parse_search(page: str) -> list[ListedIssue]:
    """Every issue card on one search results page, in page order (newest first)."""
    starts = [(m.start(), int(m.group(1))) for m in _CARD_RE.finditer(page)]
    issues = []
    for index, (start, issue_id) in enumerate(starts):
        end = starts[index + 1][0] if index + 1 < len(starts) else len(page)
        issues.append(_parse_card(page[start:end], issue_id))
    return issues


def _parse_card(card: str, issue_id: int) -> ListedIssue:
    title = _TITLE_RE.search(card)
    day = _DATE_RE.search(card)
    if title is None or day is None:
        raise ValueError(f"issue {issue_id}: card without number or date")
    access = _ACCESS_RE.search(card)
    parts = sorted({int(n) for n in re.findall(rf"/ro/monitorul/view/pdf/{issue_id}/part/(\d+)\"", card)})
    intro = _INTRO_RE.search(card)
    return ListedIssue(
        id=issue_id,
        number=title.group(1).strip(),
        published_on=date(int(day.group(3)), int(day.group(2)), int(day.group(1))),
        access=_clean(access.group(1)) if access else None,
        parts=tuple(parts),
        contents=tuple(parse_contents(intro.group(1))) if intro else (),
    )


def parse_contents(block: str) -> list[ContentsEntry]:
    """The contents list: `PARTEA I` headings, issuer headings in bold, then numbered acts.

    Older issues write each line as a `<p>`, newer ones as `<div>` and `<h3>`: every block tag ends a line.
    """
    entries: list[ContentsEntry] = []
    part: int | None = None
    issuer: str | None = None
    after_issuer = False
    for raw in _lines(block):
        text = _clean(raw)
        if not text:
            continue
        if heading := _PART_HEADING_RE.match(text):
            part, issuer, after_issuer = _ROMAN.get(heading.group(1)), None, False
            continue
        entry = _ENTRY_RE.match(text)
        if entry is None:
            if "strong>" in raw:  # a bold issuer heading, possibly split over lines by <br />
                issuer = f"{issuer} / {text}" if after_issuer and issuer else text
                after_issuer = True
            continue
        after_issuer = False
        title = entry.group(2).strip()
        act_number, act_date = None, None
        if ref := _ACT_REF_RE.search(title):
            act_number = ref.group(1).strip()
            act_date = _act_date(ref.group(2), ref.group(3), ref.group(4))
        entries.append(ContentsEntry(part, issuer, int(entry.group(1)), title, act_number, act_date))
    return entries


def _lines(block: str) -> list[str]:
    """The block split into lines at block tags, keeping inline markup such as `<strong>`."""
    return [line for line in _BLOCK_BREAK_RE.split(block) if line.strip()]


def _act_date(day: str, month: str, year: str) -> date | None:
    number = MONTHS.get(month.lower())
    try:
        return date(int(year), number, int(day)) if number else None
    except ValueError:
        return None


def parse_viewer(page: str) -> PdfLocation | None:
    """The PDF file name and upload folder from a viewer page, or None when the page has no document."""
    document = _VIEWER_DOC_RE.search(page)
    folder = _VIEWER_FOLDER_RE.search(page)
    if document is None or folder is None:
        return None
    return PdfLocation(document.group(1), folder.group(1))


def _clean(fragment: str) -> str:
    text = re.sub(r"<br\s*/?>", " ", fragment)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    return re.sub(r"\s+", " ", text).strip()
