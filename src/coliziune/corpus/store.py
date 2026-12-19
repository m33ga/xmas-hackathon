"""Writing an act's provisions into the corpus tables (contract 2).

`replace_act` rewrites everything stored for one act in one transaction: its provisions, their versions,
the references from or to them, and their chunks. A rebuild therefore always starts again from the
stored originals, and running it twice gives the same rows.
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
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
