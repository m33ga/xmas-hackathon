"""Writing an act's provisions into the corpus tables (contract 2).

`replace_act` rewrites everything stored for one act in one transaction: its provisions, their versions,
the references from or to them, and their chunks. A rebuild therefore always starts again from the
stored originals, and running it twice gives the same rows.

`add_version` stores a whole later text of an act on top of what is there: every provision whose text
changed gets a new version credited to `amended_by`, and the open version before it is closed.
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

import psycopg

from coliziune.corpus.links import Reference
from coliziune.corpus.parse import Provision


@dataclass(frozen=True, slots=True)
class ActRecord:
    id: str
    kind: str
    number: str | None
    adopted_on: date | None
    published_on: date | None
    in_force_on: date | None
    gazette_ref: str | None
    title: str
    source_sha256: str | None


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def replace_act(
    conn: psycopg.Connection,
    act: ActRecord,
    provisions: Sequence[Provision],
    references: Sequence[Reference],
    valid_from: date,
) -> None:
    """Store `provisions` as the base text of `act`, valid from `valid_from`, replacing what was there."""
    with conn.transaction():
        ids = "select id from provision where act_id = %s"
        conn.execute(f"delete from chunk where provision_id in ({ids})", (act.id,))
        conn.execute(
            f"delete from reference where from_provision in ({ids}) or to_provision in ({ids})",
            (act.id, act.id),
        )
        conn.execute(f"delete from provision_version where provision_id in ({ids})", (act.id,))
        conn.execute("delete from provision where act_id = %s", (act.id,))
        conn.execute(
            "insert into act (id, kind, number, adopted_on, published_on, in_force_on, gazette_ref, title,"
            " source_sha256) values (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
            " on conflict (id) do update set kind = excluded.kind, number = excluded.number,"
            " adopted_on = excluded.adopted_on, published_on = excluded.published_on,"
            " in_force_on = excluded.in_force_on, gazette_ref = excluded.gazette_ref, title = excluded.title,"
            " source_sha256 = excluded.source_sha256",
            (
                act.id,
                act.kind,
                act.number,
                act.adopted_on,
                act.published_on,
                act.in_force_on,
                act.gazette_ref,
                act.title,
                act.source_sha256,
            ),
        )
        with conn.cursor() as cur:
            cur.executemany(
                "insert into provision (id, act_id, parent_id, ordinal, heading) values (%s, %s, %s, %s, %s)",
                [(p.id, act.id, p.parent_id, p.ordinal, p.heading) for p in provisions],
            )
            cur.executemany(
                "insert into provision_version"
                " (provision_id, valid_from, valid_to, text, amended_by, content_hash)"
                " values (%s, %s, null, %s, null, %s)",
                [(p.id, valid_from, p.text, content_hash(p.text)) for p in provisions],
            )
            cur.executemany(
                "insert into reference (from_provision, from_valid_from, to_provision, citation)"
                " values (%s, %s, %s, %s)",
                [(r.from_provision, valid_from, r.to_provision, r.citation) for r in references],
            )


@dataclass
class VersionStats:
    changed: int = 0
    """Provisions with a new text (new ones included)."""
    added: int = 0
    """Provisions that did not exist before."""
    unchanged: int = 0
    repealed: list[str] = field(default_factory=list)
    """Provisions in force before that the new text does not have: stored as repealed (empty text)."""
    references: int = 0


class NewerVersions(Exception):
    """The act already has versions from the given date or later, written by something else."""


def add_version(
    conn: psycopg.Connection,
    act: ActRecord,
    provisions: Sequence[Provision],
    references: Sequence[Reference],
    valid_from: date,
    amended_by: ActRecord,
) -> VersionStats:
    """Store `provisions`, the whole text of `act` from `valid_from`, as versions credited to `amended_by`.

    Provisions whose open version has the same text keep it. Changed and new ones get a version from
    `valid_from` and the open one is closed there; provisions in force that the text lacks get an empty
    (repealed) version. `act` is created when it is not stored yet and left as it is otherwise.

    Running it again with the same `amended_by` first removes what the previous run wrote, so it gives the
    same rows. It refuses (NewerVersions) when the act has versions from `valid_from` on by another source.
    """
    with conn.transaction():
        ids = "select id from provision where act_id = %s"
        newer = conn.execute(
            f"select count(*) from provision_version where provision_id in ({ids})"
            " and valid_from >= %s and amended_by is distinct from %s",
            (act.id, valid_from, amended_by.id),
        ).fetchone()
        if newer is not None and newer[0]:
            raise NewerVersions(
                f"{act.id} has {newer[0]} version(s) from {valid_from} on, not written by {amended_by.id}"
            )
        _undo_versions(conn, act.id, amended_by.id)
        for record, conflict in ((act, "do nothing"), (amended_by, _UPDATE_ACT)):
            conn.execute(_INSERT_ACT + conflict, _act_row(record))
        current = dict(
            conn.execute(
                f"select provision_id, text from provision_version where provision_id in ({ids})"
                " and valid_to is null",
                (act.id,),
            ).fetchall()
        )
        known = {row[0] for row in conn.execute(ids, (act.id,)).fetchall()}
        stats = VersionStats()
        changed: list[Provision] = []
        for provision in provisions:
            if provision.id not in known:
                stats.added += 1
            if current.get(provision.id) == provision.text:
                stats.unchanged += 1
            else:
                changed.append(provision)
        given = {p.id for p in provisions}
        stats.repealed = sorted(pid for pid, text in current.items() if pid not in given and text.strip())
        stats.changed = len(changed)
        closing = [p.id for p in changed if p.id in current] + stats.repealed
        new_ids = {p.id for p in changed}
        with conn.cursor() as cur:
            cur.executemany(
                "insert into provision (id, act_id, parent_id, ordinal, heading) values (%s, %s, %s, %s, %s)"
                " on conflict (id) do update set ordinal = excluded.ordinal, heading = excluded.heading",
                [(p.id, act.id, p.parent_id, p.ordinal, p.heading) for p in provisions],
            )
            cur.executemany(
                "update provision_version set valid_to = %s where provision_id = %s and valid_to is null",
                [(valid_from, pid) for pid in closing],
            )
            cur.executemany(
                "insert into provision_version"
                " (provision_id, valid_from, valid_to, text, amended_by, content_hash)"
                " values (%s, %s, null, %s, %s, %s)",
                [(p.id, valid_from, p.text, amended_by.id, content_hash(p.text)) for p in changed]
                + [(pid, valid_from, "", amended_by.id, content_hash("")) for pid in stats.repealed],
            )
            rows = [(r.from_provision, valid_from, r.to_provision, r.citation) for r in references]
            rows = [row for row in rows if row[0] in new_ids]
            cur.executemany(
                "insert into reference (from_provision, from_valid_from, to_provision, citation)"
                " values (%s, %s, %s, %s)",
                rows,
            )
        stats.references = len(rows)
        return stats


def _undo_versions(conn: psycopg.Connection, act_id: str, amended_by: str) -> None:
    """Remove the versions of `act_id` credited to `amended_by`, reopening the ones they closed."""
    written = conn.execute(
        "select provision_id, valid_from from provision_version where amended_by = %s"
        " and provision_id in (select id from provision where act_id = %s)",
        (amended_by, act_id),
    ).fetchall()
    if not written:
        return
    with conn.cursor() as cur:
        cur.executemany("delete from chunk where provision_id = %s and valid_from = %s", written)
        cur.executemany("delete from reference where from_provision = %s and from_valid_from = %s", written)
        cur.executemany("delete from provision_version where provision_id = %s and valid_from = %s", written)
        cur.executemany(
            "update provision_version set valid_to = null where provision_id = %s and valid_to = %s",
            written,
        )
    drop_orphans(conn, act_id)


def drop_orphans(conn: psycopg.Connection, act_id: str) -> None:
    """Delete the provisions of `act_id` left without any version, leaves first."""
    while True:
        deleted = conn.execute(
            "delete from provision p where p.act_id = %s"
            " and not exists (select 1 from provision_version v where v.provision_id = p.id)"
            " and not exists (select 1 from reference r where r.to_provision = p.id)"
            " and not exists (select 1 from provision c where c.parent_id = p.id)",
            (act_id,),
        ).rowcount
        if not deleted:
            break


_INSERT_ACT = (
    "insert into act (id, kind, number, adopted_on, published_on, in_force_on, gazette_ref, title,"
    " source_sha256) values (%s, %s, %s, %s, %s, %s, %s, %s, %s) on conflict (id) "
)
_UPDATE_ACT = (
    "do update set kind = excluded.kind, number = excluded.number,"
    " adopted_on = excluded.adopted_on, published_on = excluded.published_on,"
    " in_force_on = excluded.in_force_on, gazette_ref = excluded.gazette_ref, title = excluded.title,"
    " source_sha256 = excluded.source_sha256"
)


def _act_row(act: ActRecord) -> tuple[object, ...]:
    return (
        act.id,
        act.kind,
        act.number,
        act.adopted_on,
        act.published_on,
        act.in_force_on,
        act.gazette_ref,
        act.title,
        act.source_sha256,
    )
