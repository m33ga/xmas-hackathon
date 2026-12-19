"""`coliziune bills sync`: every bill on the Parliament portal, with its documents and its text.

For each bill in the portal list, the details are fetched when the bill is new, when its list entry changed,
or when it is still in progress and was last checked longer ago than `recheck`. A bill whose details did not
change is left as it is. The best text document of each bill is downloaded once, kept in the raw store and
its text extracted. Each bill is written in its own transaction, so one failure does not undo the others.
Running the sync twice in a row changes nothing.
"""

import hashlib
import json
import logging
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import psycopg

from coliziune.bills.documents import best_text_document, document_kind
from coliziune.bills.extract import NoText, document_text
from coliziune.sources.parlament import Download, PortalError, portal_date
from coliziune.sources.raw import RawStore

log = logging.getLogger(__name__)

JOB = "sync-bills"
SOURCE = "parlament"
FINAL_STATUSES = frozenset({"Publicat", "Promulgată", "Retras", "Respins", "Proiect comasat"})
"""Statuses after which a bill no longer changes; fetched again only when their list entry changes."""


class Portal(Protocol):
    def iter_materials(self) -> Iterable[dict[str, Any]]: ...
    def material_details(self, material_id: str) -> dict[str, Any]: ...
    def download(self, document_id: str, url: str) -> Download: ...


@dataclass
class SyncStats:
    listed: int = 0
    new: int = 0
    changed: int = 0
    unchanged: int = 0
    skipped: int = 0
    documents_added: int = 0
    texts_extracted: int = 0
    texts_missing: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class Known:
    list_hash: str | None
    content_hash: str
    status: str | None
    checked_at: datetime | None


def content_hash(value: Any) -> str:
    """sha256 of the value as canonical JSON."""
    canonical = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def needs_details(
    known: Known | None, list_hash: str, status: str | None, now: datetime, recheck: timedelta, full: bool
) -> bool:
    """Whether the bill's details must be fetched in this run."""
    if full or known is None or known.list_hash != list_hash:
        return True
    if status in FINAL_STATUSES:
        return False
    return known.checked_at is None or now - known.checked_at >= recheck


def sync_bills(
    conn: psycopg.Connection,
    portal: Portal,
    store: RawStore,
    *,
    now: datetime | None = None,
    recheck: timedelta = timedelta(days=1),
    full: bool = False,
    limit: int | None = None,
) -> SyncStats:
    """Bring the `bill` and `bill_document` tables up to date. Needs an autocommit connection."""
    now = now or datetime.now(UTC)
    stats = SyncStats()
    known = _known_bills(conn)
    for index, item in enumerate(portal.iter_materials()):
        if limit is not None and index >= limit:
            break
        stats.listed += 1
        bill_id = str(item["Id"])
        list_hash = content_hash(item)
        previous = known.get(bill_id)
        if not needs_details(previous, list_hash, item.get("StatusGroupTitle"), now, recheck, full):
            stats.skipped += 1
            continue
        try:
            with conn.transaction():
                _sync_bill(conn, portal, store, item, list_hash, previous, now, stats)
        except (PortalError, psycopg.Error, ValueError, KeyError, OSError) as error:
            log.warning("bill %s failed: %s", bill_id, error)
            stats.failed.append(f"{bill_id}: {type(error).__name__}: {error}")
    return stats


def _known_bills(conn: psycopg.Connection) -> dict[str, Known]:
    rows = conn.execute("select id, list_hash, content_hash, status, checked_at from bill").fetchall()
    return {str(row[0]): Known(row[1], row[2], row[3], row[4]) for row in rows}


def _sync_bill(
    conn: psycopg.Connection,
    portal: Portal,
    store: RawStore,
    item: dict[str, Any],
    list_hash: str,
    previous: Known | None,
    now: datetime,
    stats: SyncStats,
) -> None:
    bill_id = str(item["Id"])
    details = portal.material_details(bill_id)
    details_hash = content_hash(details)
    if previous is not None and previous.content_hash == details_hash:
        conn.execute(
            "update bill set list_hash = %s, checked_at = %s where id = %s", (list_hash, now, bill_id)
        )
        stats.unchanged += 1
        return
    _upsert_bill(conn, item, details, details_hash, list_hash, now)
    if previous is None:
        stats.new += 1
    else:
        stats.changed += 1
    documents = details.get("Documents") or []
    stats.documents_added += _upsert_documents(conn, bill_id, documents)
    best = best_text_document(documents)
    if best is None:
        stats.texts_missing.append(f"{bill_id}: no text document")
        return
    _fetch_text(conn, portal, store, bill_id, best, now, stats)


def _upsert_bill(
    conn: psycopg.Connection,
    item: dict[str, Any],
    details: dict[str, Any],
    details_hash: str,
    list_hash: str,
    now: datetime,
) -> None:
    conn.execute(
        """
        insert into bill (id, registration_number, registered_on, title, kind, status, responsible_committee,
                          authors, details, content_hash, updated_at, list_hash, checked_at)
        values (%(id)s, %(number)s, %(registered_on)s, %(title)s, %(kind)s, %(status)s, %(committee)s,
                %(authors)s, %(details)s, %(hash)s, %(now)s, %(list_hash)s, %(now)s)
        on conflict (id) do update set
          registration_number = excluded.registration_number, registered_on = excluded.registered_on,
          title = excluded.title, kind = excluded.kind, status = excluded.status,
          responsible_committee = excluded.responsible_committee, authors = excluded.authors,
          details = excluded.details, content_hash = excluded.content_hash, updated_at = excluded.updated_at,
          list_hash = excluded.list_hash, checked_at = excluded.checked_at
        """,
        {
            "id": str(item["Id"]),
            "number": item.get("RegistrationNumber"),
            "registered_on": portal_date(item.get("RegistrationDate")),
            "title": (item.get("Title") or details.get("Title") or "").strip(),
            "kind": item.get("TypeTitle"),
            "status": item.get("StatusGroupTitle"),
            "committee": item.get("ResponsibleCommittee"),
            "authors": json.dumps(details.get("Authors") or item.get("Authors") or [], ensure_ascii=False),
            "details": json.dumps(details, ensure_ascii=False),
            "hash": details_hash,
            "now": now,
            "list_hash": list_hash,
        },
    )


def _upsert_documents(conn: psycopg.Connection, bill_id: str, documents: list[dict[str, Any]]) -> int:
    added = 0
    for doc in documents:
        title = " ".join(str(doc.get("Title") or "").split())
        row = conn.execute(
            """
            insert into bill_document (id, bill_id, title, kind) values (%s, %s, %s, %s)
            on conflict (id) do update set title = excluded.title, kind = excluded.kind
            returning (xmax = 0)
            """,
            (str(doc["Id"]), bill_id, title, document_kind(title)),
        ).fetchone()
        added += bool(row and row[0])
    return added


def _fetch_text(
    conn: psycopg.Connection,
    portal: Portal,
    store: RawStore,
    bill_id: str,
    doc: dict[str, Any],
    now: datetime,
    stats: SyncStats,
) -> None:
    doc_id = str(doc["Id"])
    row = conn.execute(
        "select d.source_sha256, d.text, s.path, s.media_type from bill_document d"
        " left join source_document s on s.sha256 = d.source_sha256 where d.id = %s",
        (doc_id,),
    ).fetchone()
    if row is not None and row[0] is not None and row[1] is not None:
        return  # done in an earlier run; the portal does not replace a document under the same id
    if row is not None and row[0] is not None:
        sha256, data, media_type = row[0], store.read(row[2]), row[3]  # stored earlier, text not read yet
    else:
        download = portal.download(doc_id, doc["Url"])
        data, media_type = download.data, download.media_type
        sha256 = store.put(
            conn, data, source=SOURCE, url=download.url, media_type=media_type, retrieved_at=now
        )
    try:
        text, method = document_text(data, media_type)
    except NoText as reason:
        text, method = None, None
        stats.texts_missing.append(f"{bill_id}: {reason}")
    conn.execute(
        "update bill_document set source_sha256 = %s, text = %s where id = %s", (sha256, text, doc_id)
    )
    if text is not None:
        stats.texts_extracted += 1
        log.info("bill %s: text from %s (%s, %d chars)", bill_id, doc_id, method, len(text))
