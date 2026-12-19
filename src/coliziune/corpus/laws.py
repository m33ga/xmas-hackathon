"""Laws inside stored Monitorul issues: which may amend a code, where they are, and their text.

An issue's contents (`gazette_issue.contents`) list its acts by number. A law that may amend a code is
a Part I entry titled `Lege ...` whose title speaks of amending (modificare, completare, abrogare) or
names the Criminal Code; omnibus laws (`pentru modificarea unor acte normative`) do not name the codes
they amend, which is why every amending title is read.

To keep this fast on issues of a hundred pages, the pages are first read with pdfium's plain text to find
where the law's title (`77` and `L E G E`) and the next act start; only those pages are then read column
by column. The law runs from its bold title to the next act's title. Its text is kept in `gazette_act`.
"""

import logging
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from typing import Any

import psycopg

from coliziune.contracts import numbered_act_id
from coliziune.corpus.segment import clean
from coliziune.corpus.text import dehyphenate
from coliziune.extract import Line, pdf_text
from coliziune.extract.pdf import page_texts
from coliziune.sources.raw import RawStore

log = logging.getLogger(__name__)

_AMENDING_TITLE_RE = re.compile(r"\b(?:modific|complet|abrog)\w*", re.IGNORECASE)
_CODE_TITLE_RE = re.compile(r"\bCod(?:ul|ului)\s+penal\b", re.IGNORECASE)
_LETTERS = "A-ZĂÎÂȘŞȚŢ"
TITLE_RE = re.compile(rf"^(\d+)\s+[{_LETTERS}](?:\s*[{_LETTERS}])+$")
"""An act's title line in the column-aware text: `77 L E G E`, `195 CODUL PENAL`."""
_SPACED_WORD_RE = re.compile(rf"^\s*(?:[{_LETTERS}]\s+){{2,}}[{_LETTERS}]\s*$")
MAX_PAGES = 16
"""How many pages after its title a law may run when the next act cannot be found."""


@dataclass(frozen=True, slots=True)
class LawEntry:
    issue_id: int
    published_on: date
    issue_number: str
    entry: int
    title: str
    act_number: str | None
    act_date: date | None

    @property
    def act_id(self) -> str:
        number = re.match(r"\d+", self.act_number or "")
        year = (self.act_date or self.published_on).year
        if number is None:
            raise ValueError(f"entry {self.entry} of issue {self.issue_id} has no law number")
        return numbered_act_id("lege", year, int(number.group()))

    @property
    def gazette_ref(self) -> str:
        return f"MO{self.issue_number}/{self.published_on.strftime('%d.%m.%Y')} art.{self.entry}"


def is_candidate(entry: dict[str, Any]) -> bool:
    """A Part I law whose title speaks of amending, or names the Criminal Code."""
    title = entry.get("title") or ""
    if entry.get("part") not in (1, None) or not title.lower().startswith("lege"):
        return False
    return bool(_AMENDING_TITLE_RE.search(title) or _CODE_TITLE_RE.search(title))


def candidate_entries(conn: psycopg.Connection, since: date, until: date) -> list[LawEntry]:
    """Candidate laws of the issues published in `since`..`until` whose PDF is stored, oldest first."""
    rows = conn.execute(
        "select id, published_on, number, contents from gazette_issue"
        " where source_sha256 is not null and published_on between %s and %s order by published_on, id",
        (since, until),
    ).fetchall()
    entries = []
    for issue_id, published_on, number, contents in rows:
        for item in contents:
            if is_candidate(item) and item.get("act_number"):
                act_date = date.fromisoformat(item["act_date"]) if item.get("act_date") else None
                entries.append(
                    LawEntry(
                        issue_id,
                        published_on,
                        number,
                        item["number"],
                        item["title"],
                        item["act_number"],
                        act_date,
                    )
                )
    return entries


def title_pages(texts: Sequence[str], entry: int) -> list[int]:
    """0-based pages whose plain text may hold the title of act `entry` (its number and a spaced word).

    pdfium does not keep the reading order, so the number and `L E G E` may be far apart on the page, and a
    page number may equal the entry number: each candidate is confirmed on the column-aware text.
    """
    return [i for i, text in enumerate(texts) if _has_title(text, entry)]


def page_range(texts: Sequence[str], start: int, entry: int, others: Sequence[int]) -> list[int]:
    """1-based pages from `start` (0-based) to the page where one of the next acts starts."""
    following = sorted(n for n in others if n > entry)[:3]
    end = min(start + MAX_PAGES, len(texts) - 1)
    for i in range(start + 1, end + 1):
        if any(_has_title(texts[i], n) for n in following):
            end = i
            break
    return list(range(start + 1, end + 2))


def _has_title(text: str, number: int) -> bool:
    lines = [line.strip() for line in text.splitlines()]
    if any(re.fullmatch(rf"{number}\s+(?:[{_LETTERS}]\s+){{2,}}[{_LETTERS}]", line) for line in lines):
        return True
    return str(number) in lines and any(_SPACED_WORD_RE.match(line) for line in lines)


def act_lines(lines: Sequence[Line], entry: int) -> list[Line]:
    """The lines of act `entry`: from its bold title to the next act's title or an issuer heading."""
    start = next(
        (
            i
            for i, line in enumerate(lines)
            if line.bold and (m := TITLE_RE.match(line.text)) and int(m.group(1)) == entry
        ),
        None,
    )
    if start is None:
        return []
    end = len(lines)
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if line.bold and (TITLE_RE.match(line.text) or line.text.startswith("Acte ale ")):
            end = i
            break
    return list(lines[start:end])


def law_text(lines: Sequence[Line]) -> str:
    return "\n".join(dehyphenate(line.text for line in clean(lines)))


@dataclass
class ExtractStats:
    candidates: int = 0
    extracted: int = 0
    already: int = 0
    not_found: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def extract_laws(conn: psycopg.Connection, store: RawStore, since: date, until: date) -> ExtractStats:
    """Read every candidate law of the stored issues into `gazette_act`, once."""
    stats = ExtractStats()
    entries = candidate_entries(conn, since, until)
    stats.candidates = len(entries)
    done = {(r[0], r[1]) for r in conn.execute("select issue_id, entry from gazette_act").fetchall()}
    by_issue: dict[int, list[LawEntry]] = {}
    for entry in entries:
        if (entry.issue_id, entry.entry) in done:
            stats.already += 1
        else:
            by_issue.setdefault(entry.issue_id, []).append(entry)
    for issue_id, todo in by_issue.items():
        try:
            path, contents = conn.execute(
                "select d.path, g.contents from gazette_issue g join source_document d"
                " on d.sha256 = g.source_sha256 where g.id = %s",
                (issue_id,),
            ).fetchone()
            data = store.read(path)
            texts = page_texts(data)
        except (OSError, psycopg.Error, ValueError, TypeError) as error:
            stats.failed += [f"{e.gazette_ref}: {type(error).__name__}: {error}" for e in todo]
            continue
        numbers = [int(item["number"]) for item in contents if item.get("part") in (1, None)]
        for entry in todo:
            pages, lines = [], []
            for start in title_pages(texts, entry.entry):
                pages = page_range(texts, start, entry.entry, numbers)
                lines = act_lines(pdf_text(data, pages).lines, entry.entry)
                if lines:
                    break
            if not lines:
                stats.not_found.append(f"{entry.gazette_ref} ({entry.title[:60]})")
                continue
            try:
                with conn.transaction():
                    conn.execute(
                        "insert into gazette_act (issue_id, entry, act_id, title, adopted_on, pages, text,"
                        " extracted_at) values (%s, %s, %s, %s, %s, %s, %s, %s)",
                        (
                            entry.issue_id,
                            entry.entry,
                            entry.act_id,
                            entry.title,
                            entry.act_date,
                            pages,
                            law_text(lines),
                            datetime.now(UTC),
                        ),
                    )
                stats.extracted += 1
            except (psycopg.Error, ValueError) as error:
                stats.failed.append(f"{entry.gazette_ref}: {type(error).__name__}: {error}")
        log.info("issue %s: %d law(s) read", issue_id, len(todo))
    return stats
