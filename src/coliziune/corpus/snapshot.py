"""`coliziune corpus import-snapshot --act cp`: the backup corpus, the State Register's consolidated text.

Our pipeline (gazette sync, corpus rebuild, amendment replay) is the source of truth. When it is unavailable
or incomplete, this module loads a committed consolidated text of a code instead: the text of the State
Register of Legal Acts (Registrul de stat al actelor juridice, lex.justice.md) in force on a given day.
Official texts are not under copyright in Moldova (Law 139/2010). `ops bootstrap` and `ops daily`
(`config/schedule.yaml`) build the corpus as base text, snapshot, then replay of the later laws.

Each snapshot is a pair of files in `corpus/snapshots/md-<act>/`: `<in force>.md`, the register's text as
published, one paragraph per line, and `<in force>.json`, its metadata (`in_force` is the day the newest
amendment in the text took effect). The Criminal Code snapshot is in force from 2019-01-12; later
amendments are not in it.

Reading the text:

- It starts at `Articolul 1.`; before it are the register's header and list of amending acts.
- Lines in square brackets are the register's notes (`[Art.326 al.(1) în redacția LP245 ...]`) and are
  dropped. Structural headings (part, chapter, section, all-capital titles) and the closing signature end
  the open article. A lowercase line right after `Articolul N.` continues its caption.
- Superscripts were lost as plain digits: `Articolul 3261` is art. 326¹, `(11)` is alin. (1¹), `a1)` is
  lit. a¹). They are restored from the numbering: a number is read as printed when it can follow the
  previous sibling (`coliziune.corpus.parse.follows`), otherwise it is split into number and superscript.
  Superscripts in citations (`art.3261`) are restored when exactly one split names an article.

The lines then go through `coliziune.corpus.parse.parse_code` and `coliziune.corpus.links.link`, and
`coliziune.corpus.store.add_version` stores them as versions from `in_force` on top of the base text,
credited to the act `registru-<year>-<number>` (kind `snapshot`, its source document from `registru`), so
every version taken from a snapshot says where it came from. Without a base text the act is created from
the snapshot alone. `coliziune corpus rebuild` replaces the act and drops these versions; import again
afterwards.

With `replay=True` the amending laws in force after the snapshot's day are then replayed on top of it
(`coliziune.corpus.consolidate`, the same replay as `corpus rebuild`), so the corpus reaches the current
text: the base text, the snapshot, then every later law read from the stored gazette issues. Versions of
laws after the snapshot's day already in the corpus are replaced by this replay. It refuses when laws
before that day were replayed (a full `corpus rebuild`): their amendment log would be lost; rebuild with
`--base-only` first.
"""

import json
import re
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg

from coliziune.corpus.consolidate import Law, laws_after, replay_laws, store_replay
from coliziune.corpus.laws import extract_laws
from coliziune.corpus.links import link
from coliziune.corpus.parse import SUP, follows, parse_code
from coliziune.corpus.store import ActRecord, NewerVersions, add_version, drop_orphans
from coliziune.corpus.text import normalise
from coliziune.extract import Line
from coliziune.sources.raw import RawStore

JOB = "corpus-import-snapshot"
SOURCE = "registru"
"""`source_document.source` of a snapshot: the State Register of Legal Acts."""
KIND = "snapshot"
SNAPSHOTS_DIR = Path(__file__).resolve().parents[3] / "corpus" / "snapshots"

DEFAULT_SNAPSHOTS: dict[str, str] = {"cp": "2019-01-12"}
"""The committed snapshot of each act, by its in-force day."""


class MissingSnapshot(Exception):
    """The snapshot text, or its metadata next to it, is not where it was looked for."""


@dataclass
class ImportStats:
    act: str = ""
    snapshot_act: str = ""
    valid_from: str = ""
    source_url: str = ""
    lines: int = 0
    articles: int = 0
    provisions: int = 0
    changed: int = 0
    added: int = 0
    unchanged: int = 0
    repealed: list[str] = field(default_factory=list)
    references: int = 0
    external_references: int = 0
    unresolved_references: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    """Lines the numbering could not place, e.g. a duplicated alineat in the register's text (art. 351)."""
    laws_read: dict[str, Any] = field(default_factory=dict)
    consolidation: dict[str, Any] = field(default_factory=dict)
    """With `replay`: the laws in force after the snapshot's day, replayed on top of it."""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def default_file(act: str) -> Path:
    try:
        day = DEFAULT_SNAPSHOTS[act]
    except KeyError:
        known = ", ".join(DEFAULT_SNAPSHOTS)
        raise ValueError(f"no snapshot committed for {act!r}; known: {known}") from None
    return SNAPSHOTS_DIR / f"md-{act}" / f"{day}.md"


_ARTICLE_RE = re.compile(r"^Articolul\s+(\d+)\s*(?:\.|(?=-))(.*)$")
_ALIN_RE = re.compile(r"^\((\d+)\)(.*)$")
_POINT_RE = re.compile(r"^(\d+)\)(.*)$")
_LETTER_RE = re.compile(r"^([a-z])(\d+)\)(.*)$")
_NOTE_RE = re.compile(r"^\[.*\]$")
_REPEALED_RE = re.compile(r"^-\s*(?:exclus|abrogat)", re.IGNORECASE)
_HEADING_RE = re.compile(
    r"^(?:PARTEA|Partea|TITLUL|Titlul|CAPITOLUL|Capitolul|SECȚIUNEA|Secțiunea|PREȘEDINTELE)\b"
)
_TO_SUP = str.maketrans("0123456789", SUP)
_CITATION_RE = re.compile(
    r"\b(?:art\.|articolul|articolele|articolului)\s*\d+(?:\s*(?:,|și|sau|ori|-|\u2013)\s*\d+\b(?!\)))*"
)
"""`art.` and the article numbers after it: `art.60 și 97`, `art. 2641 , 303, 314`."""


def to_lines(text: str) -> tuple[list[Line], list[str]]:
    """The register's text as lines for `parse_code`: headings bold, superscripts restored."""
    rows = [normalise(row) for row in text.splitlines()]
    start = next((i for i, row in enumerate(rows) if re.match(r"^Articolul\s+1\s*\.", row)), None)
    if start is None:
        raise ValueError("no `Articolul 1.` line: not a code text")
    reader = _Reader()
    for row in rows[start:]:
        if row and not _NOTE_RE.match(row):
            reader.feed(row)
    articles = {line.text.split(".")[0].removeprefix("Articolul ") for line in reader.lines if line.bold}
    lines = [
        line if line.bold else replace(line, text=restore_citations(line.text, articles))
        for line in reader.lines
    ]
    return lines, reader.problems


def restore_citations(text: str, articles: set[str]) -> str:
    """Superscripts in article citations: `art.2171 alin.(3)` is art. 217¹ when 2171 is no article.

    Each number after `art.` (or in a list after it) that is not an article of the code is split into
    number and superscript when exactly one split names an article. Others are left as printed.
    """

    def number(match: re.Match[str]) -> str:
        digits = match.group()
        if digits in articles or len(digits) < 3:
            return digits
        splits = [
            digits[:i] + digits[i:].translate(_TO_SUP) for i in range(1, len(digits)) if digits[i] != "0"
        ]
        found = [split for split in splits if split in articles]
        return found[0] if len(found) == 1 else digits

    return _CITATION_RE.sub(lambda match: re.sub(r"\d+", number, match.group()), text)


class _Reader:
    def __init__(self) -> None:
        self.lines: list[Line] = []
        self.problems: list[str] = []
        self.article: str | None = None
        self.alin: str | None = None
        self.point: str | None = None
        self.caption = False

    def feed(self, row: str) -> None:
        if match := _ARTICLE_RE.match(row):
            value = self._restore("art", self.article, match.group(1))
            self.article, self.alin, self.point = value, None, None
            rest = match.group(2).strip()
            if _REPEALED_RE.match(rest):  # `Articolul 31. - exclus`: the words are its text, not a caption
                self.caption = False
                self._add(f"Articolul {value}.", bold=True)
                self._add(rest, bold=False)
            else:
                self.caption = True
                self._add(f"Articolul {value}. {rest}", bold=True)
            return
        if _is_heading(row):
            self.article, self.caption = None, False
            self._add(row, bold=True)
            return
        if self.caption and row[0].islower() and not _is_marker(row):
            self._add(row, bold=True)
            return
        self.caption = False
        if self.article is not None:
            row = self._markers(row)
        self._add(row, bold=False)

    def _markers(self, row: str) -> str:
        if match := _ALIN_RE.match(row):
            value = self._restore("alin", self.alin, match.group(1))
            self.alin, self.point = value, None
            return f"({value}){match.group(2)}"
        if match := _POINT_RE.match(row):
            value = self._restore("pct", self.point, match.group(1))
            self.point = value
            return f"{value}){match.group(2)}"
        if match := _LETTER_RE.match(row):
            return f"{match.group(1)}{match.group(2).translate(_TO_SUP)}){match.group(3)}"
        return row

    def _restore(self, kind: str, previous: str | None, digits: str) -> str:
        value = restore(kind, previous, digits)
        if value is None:
            where = f"after {kind} {previous}" if previous else "first"
            self.problems.append(f"art. {self.article}: {kind} {digits} ({where}) does not follow")
            return digits
        return value

    def _add(self, text: str, *, bold: bool) -> None:
        self.lines.append(Line(page=1, column=0, top=float(len(self.lines)), text=text, bold=bold))


def restore(kind: str, previous: str | None, digits: str) -> str | None:
    """`digits` as printed, or split into number and superscript, whichever can follow `previous`.

    `restore("art", "10", "101") == "10¹"`, `restore("alin", "1", "11") == "1¹"`,
    `restore("alin", "10", "11") == "11"`. An article may also come after a gap (articles repealed and
    left out of the text), so it is read as printed when no reading follows closely but its number is
    higher. None when no reading follows.
    """
    if previous is None and kind == "art":
        return digits
    readings = [digits] + [
        digits[:i] + digits[i:].translate(_TO_SUP) for i in range(1, len(digits)) if digits[i] != "0"
    ]
    reading = next((r for r in readings if follows(kind, previous, r)), None)
    if reading is None and kind == "art" and previous is not None and int(digits) > int(previous.rstrip(SUP)):
        return digits
    return reading


def _is_heading(row: str) -> bool:
    if _HEADING_RE.match(row):
        return True
    letters = [c for c in row if c.isalpha()]
    return len(letters) >= 4 and all(c.isupper() for c in letters)


def _is_marker(row: str) -> bool:
    return bool(_ALIN_RE.match(row) or _POINT_RE.match(row) or re.match(r"^[a-z]\d*\)", row))


def import_snapshot(
    conn: psycopg.Connection, store: RawStore, act: str, file: Path | None = None, *, replay: bool = False
) -> ImportStats:
    """Store the snapshot of `act` as versions on top of the corpus (see the module docstring).

    `file` is the snapshot text; its metadata is the `.json` next to it. By default the committed snapshot.
    With `replay`, the laws in force after the snapshot's day are replayed on top of it.
    """
    text_path = file or default_file(act)
    meta_path = text_path.with_suffix(".json")
    if not text_path.is_file() or not meta_path.is_file():
        raise MissingSnapshot(f"no snapshot text {text_path} with its metadata {meta_path.name} next to it")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta.get("act", act) != act:
        raise ValueError(f"{meta_path} is a snapshot of {meta['act']!r}, not {act!r}")
    data = text_path.read_bytes()
    valid_from = date.fromisoformat(meta["in_force"])
    lines, problems = to_lines(data.decode("utf-8"))
    parsed = parse_code(lines, act)
    links = link(parsed.provisions, act)
    url = meta["capture_url"]
    sha256 = store.put(
        conn,
        data,
        source=SOURCE,
        url=url,
        media_type="text/markdown",
        retrieved_at=datetime.combine(date.fromisoformat(meta["capture_day"]), datetime.min.time(), UTC),
    )
    base = ActRecord(
        id=act,
        kind="code",
        number=meta.get("number"),
        adopted_on=_day(meta.get("adopted")),
        published_on=_day(meta.get("published")),
        in_force_on=None,
        gazette_ref=meta.get("gazette_ref"),
        title=meta["title"],
        source_sha256=None,
    )
    number = str(meta["number"]).split("-")[0]
    snapshot = ActRecord(
        id=f"{SOURCE}-{valid_from.year}-{number}",
        kind=KIND,
        number=None,
        adopted_on=None,
        published_on=None,
        in_force_on=valid_from,
        gazette_ref=None,
        title=(
            f"{meta['title']}: consolidated text published in the State Register"
            f" (Registrul de stat al actelor juridice), in force from {valid_from}"
        ),
        source_sha256=sha256,
    )
    laws: list[Law] = []
    if replay:  # read the stored issues first: slow, and committed law by law
        since = valid_from - timedelta(days=366)  # laws published before the day may come in force after it
        read = extract_laws(conn, store, since, date.today(), act)
        laws = [law for law in laws_after(conn, act, since) if law.in_force.on > valid_from]
    with conn.transaction():
        if replay:
            _drop_later_laws(conn, act, valid_from)
        stored = add_version(conn, base, parsed.provisions, links.references, valid_from, snapshot)
        if replay:
            consolidation = store_replay(conn, act, laws, replay_laws(act, parsed.provisions, laws))
    stats = ImportStats(
        act=act,
        snapshot_act=snapshot.id,
        valid_from=valid_from.isoformat(),
        source_url=url,
        lines=len(lines),
        articles=sum(1 for p in parsed.provisions if p.parent_id is None),
        provisions=len(parsed.provisions),
        changed=stored.changed,
        added=stored.added,
        unchanged=stored.unchanged,
        repealed=stored.repealed,
        references=stored.references,
        external_references=len(links.external),
        unresolved_references=links.unresolved,
        warnings=problems + parsed.problems,
    )
    if replay:
        stats.laws_read = read.as_dict()
        stats.consolidation = consolidation.as_dict()
    return stats


def _drop_later_laws(conn: psycopg.Connection, act: str, day: date) -> None:
    """Remove the versions of amending laws from after `day`, to be replayed again on top of the snapshot."""
    ids = "select id from provision where act_id = %s"
    laws = "select id from act where kind = 'law'"
    with conn.transaction():
        earlier = conn.execute(
            f"select count(*) from provision_version where provision_id in ({ids})"
            f" and valid_from <= %s and amended_by in ({laws})",
            (act, day),
        ).fetchone()
        if earlier is not None and earlier[0]:
            raise NewerVersions(
                f"{act} has {earlier[0]} version(s) from laws replayed up to {day}: their amendment log would"
                f" be lost; run `coliziune corpus rebuild --act {act} --base-only` first"
            )
        written = conn.execute(
            f"select provision_id, valid_from from provision_version where provision_id in ({ids})"
            f" and valid_from > %s and amended_by in ({laws})",
            (act, day),
        ).fetchall()
        with conn.cursor() as cur:
            cur.executemany("delete from chunk where provision_id = %s and valid_from = %s", written)
            cur.executemany(
                "delete from reference where from_provision = %s and from_valid_from = %s", written
            )
            cur.executemany(
                "delete from provision_version where provision_id = %s and valid_from = %s", written
            )
        conn.execute(
            f"update provision_version set valid_to = null where provision_id in ({ids}) and valid_to > %s",
            (act, day),
        )
        drop_orphans(conn, act)


def _day(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None
