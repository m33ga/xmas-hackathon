"""`coliziune gazette sync`: Monitorul Oficial issues and their PDFs into `gazette_issue` and the raw store.

The search is read one calendar month at a time, newest issues first. For each listed issue:

- its listing entry (number, date, access label, parts, contents) is stored or updated;
- when no PDF is stored for it yet, the PDF is fetched once and kept in the raw store. Part I holds the laws,
  Parliament decisions and decrees, so it is the part we keep when an issue is split into parts; issues
  without parts (the older ones) are kept whole.

Each issue is written in its own transaction, so one failure does not undo the others. An issue whose PDF is
stored is never downloaded again (unless `refetch`), so running the sync twice in a row changes nothing.
"""

import hashlib
import json
import logging
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol

import psycopg
from psycopg.types.json import Jsonb

from coliziune.sources.monitorul.client import Download, GazetteError
from coliziune.sources.monitorul.pages import ListedIssue, PdfLocation
from coliziune.sources.raw import RawStore

log = logging.getLogger(__name__)

JOB = "sync-gazette"
SOURCE = "monitorul"
FIRST_DAY = date(2009, 1, 1)
"""Scope of the hackathon corpus: every law published since 2009 (docs/data-pipeline.md)."""
OVERLAP = timedelta(days=14)
"""An incremental run starts this long before the newest issue already stored, to catch late listings."""
LAWS_PART = 1


class Gazette(Protocol):
    def iter_issues(self, start: date, end: date) -> Iterable[ListedIssue]: ...
    def locate_pdf(self, issue_id: int, part: int | None = None) -> PdfLocation | None: ...
    def download(self, location: PdfLocation) -> Download: ...


@dataclass
class SyncStats:
    since: str = ""
    until: str = ""
    listed: int = 0
    new: int = 0
    changed: int = 0
    unchanged: int = 0
    pdfs_stored: int = 0
    skipped_without_laws: int = 0
    no_document: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class Known:
    list_hash: str
    source_sha256: str | None


def listing_hash(issue: ListedIssue) -> str:
    """sha256 of the listing entry as canonical JSON."""
    value = {
        "number": issue.number,
        "published_on": issue.published_on.isoformat(),
        "access": issue.access,
        "parts": list(issue.parts),
        "contents": issue.contents_json(),
    }
    canonical = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def month_windows(since: date, until: date) -> Iterator[tuple[date, date]]:
    """Calendar-month windows covering `since`..`until`, newest first."""
    if since > until:
        return
    start = until.replace(day=1)
    while True:
        end = min(until, (start + timedelta(days=32)).replace(day=1) - timedelta(days=1))
        yield max(start, since), end
        if start <= since:
            return
        start = (start - timedelta(days=1)).replace(day=1)


def default_since(conn: psycopg.Connection) -> date:
    """From two weeks before the newest stored issue, or from 2009 when nothing is stored yet."""
    newest = conn.execute("select max(published_on) from gazette_issue").fetchone()[0]
    return newest - OVERLAP if newest else FIRST_DAY


def sync_gazette(
    conn: psycopg.Connection,
    gazette: Gazette,
    store: RawStore,
    *,
    since: date,
    until: date,
    now: datetime | None = None,
    limit: int | None = None,
    refetch: bool = False,
    laws_only: bool = False,
) -> SyncStats:
    """Bring `gazette_issue` and the raw store up to date for issues published `since`..`until`.

    With an autocommit connection each issue is committed on its own; inside an open transaction each
    issue is a savepoint, and the caller decides.

    With `laws_only`, an issue whose contents hold no law in Part I keeps its listing but not its PDF, for
    a faster backfill of what consolidation needs; a later sync without it fetches the rest.
    """
    now = now or datetime.now(UTC)
    stats = SyncStats(since=since.isoformat(), until=until.isoformat())
    known = _known_issues(conn)
    for start, end in month_windows(since, until):
        try:
            for issue in gazette.iter_issues(start, end):
                if limit is not None and stats.listed >= limit:
                    return stats
                stats.listed += 1
                try:
                    with conn.transaction():
                        _sync_issue(
                            conn, gazette, store, issue, known.get(issue.id), now, refetch, stats, laws_only
                        )
                except (GazetteError, psycopg.Error, ValueError, OSError) as error:
                    log.warning("issue %s failed: %s", issue.id, error)
                    stats.failed.append(f"{issue.id}: {type(error).__name__}: {error}")
        except GazetteError as error:  # the search itself failed (network): the next month may work
            log.warning("listing %s..%s failed: %s", start, end, error)
            stats.failed.append(f"listing {start.isoformat()}..{end.isoformat()}: {error}")
    return stats


def has_law(issue: ListedIssue) -> bool:
    """Whether the issue's contents list a law (`Lege ...`) in Part I."""
    return any(e.part in (1, None) and e.title.lower().startswith("lege") for e in issue.contents)


def _known_issues(conn: psycopg.Connection) -> dict[int, Known]:
    rows = conn.execute("select id, list_hash, source_sha256 from gazette_issue").fetchall()
    return {int(row[0]): Known(row[1], row[2]) for row in rows}


def _sync_issue(
    conn: psycopg.Connection,
    gazette: Gazette,
    store: RawStore,
    issue: ListedIssue,
    previous: Known | None,
    now: datetime,
    refetch: bool,
    stats: SyncStats,
    laws_only: bool = False,
) -> None:
    list_hash = listing_hash(issue)
    if previous is None:
        stats.new += 1
    elif previous.list_hash != list_hash:
        stats.changed += 1
    else:
        stats.unchanged += 1
    conn.execute(
        "insert into gazette_issue (id, number, published_on, access, parts, contents, list_hash, checked_at)"
        " values (%s, %s, %s, %s, %s, %s, %s, %s)"
        " on conflict (id) do update set number = excluded.number, published_on = excluded.published_on,"
        " access = excluded.access, parts = excluded.parts, contents = excluded.contents,"
        " list_hash = excluded.list_hash, checked_at = excluded.checked_at",
        (
            issue.id,
            issue.number,
            issue.published_on,
            issue.access,
            list(issue.parts),
            Jsonb(issue.contents_json()),
            list_hash,
            now,
        ),
    )
    if previous is not None and previous.source_sha256 and not refetch:
        return
    if laws_only and not has_law(issue):
        stats.skipped_without_laws += 1
        return
    part = LAWS_PART if LAWS_PART in issue.parts else None
    location = gazette.locate_pdf(issue.id, part)
    if location is None:
        stats.no_document.append(f"{issue.id} (Nr. {issue.number}, {issue.published_on.isoformat()})")
        return
    download = gazette.download(location)
    sha256 = store.put(
        conn, download.data, source=SOURCE, url=download.url, media_type=download.media_type, retrieved_at=now
    )
    conn.execute(
        "update gazette_issue set document = %s, source_sha256 = %s where id = %s",
        ("part-1" if part else "issue", sha256, issue.id),
    )
    stats.pdfs_stored += 1
