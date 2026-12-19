"""Read queries behind the public GET endpoints. Everything here is public: no member data beyond names."""

from typing import Any
from uuid import UUID

import psycopg

from coliziune.contracts import ChangeSet

PAGE_SIZE = 50

_REVIEW_SUMMARY = """
    select jsonb_build_object(
        'review_id', r.id, 'revision', r.revision, 'model', r.model, 'mode', r.mode, 'status', r.status,
        'risk_score', (r.result->>'risk_score')::int,
        'findings', jsonb_array_length(coalesce(r.result->'findings', '[]'::jsonb)),
        'created_at', r.created_at, 'finished_at', r.finished_at)
    from review r where r.change_set_id = {cs} order by r.revision desc, r.created_at desc limit 1
"""
"""The latest review of a change set (latest revision first), or null."""


def _page(page: int) -> tuple[int, int]:
    return PAGE_SIZE, (max(page, 1) - 1) * PAGE_SIZE


def list_bills(conn: psycopg.Connection, status: str | None, page: int) -> dict[str, Any]:
    limit, offset = _page(page)
    where = "where (%(status)s::text is null or b.status = %(status)s)"
    total = conn.execute(f"select count(*) from bill b {where}", {"status": status}).fetchone()
    rows = conn.execute(
        f"""
        select b.id, b.registration_number, b.registered_on, b.title, b.kind, b.status,
               cs.id, cs.revision, cs.body->>'status', ({_REVIEW_SUMMARY.format(cs="cs.id")})
        from bill b
        left join lateral (
            select c.id, c.revision, c.body from change_set c where c.bill_id = b.id
            order by c.revision desc limit 1
        ) cs on true
        {where}
        order by b.registered_on desc nulls last, b.registration_number desc nulls last
        limit %(limit)s offset %(offset)s
        """,
        {"status": status, "limit": limit, "offset": offset},
    ).fetchall()
    items = [
        {
            "id": r[0],
            "registration_number": r[1],
            "registered_on": r[2],
            "title": r[3],
            "kind": r[4],
            "status": r[5],
            "change_set": {"id": r[6], "revision": r[7], "status": r[8]} if r[6] else None,
            "review": r[9],
        }
        for r in rows
    ]
    return {"page": max(page, 1), "page_size": limit, "total": total[0] if total else 0, "items": items}


def get_bill(conn: psycopg.Connection, bill_id: UUID) -> dict[str, Any] | None:
    row = conn.execute(
        "select id, registration_number, registered_on, title, kind, status, responsible_committee, authors,"
        " updated_at from bill where id = %s",
        (bill_id,),
    ).fetchone()
    if row is None:
        return None
    documents = conn.execute(
        "select id, title, kind, text is not null from bill_document where bill_id = %s order by title",
        (bill_id,),
    ).fetchall()
    change_set = conn.execute(
        "select body from change_set where bill_id = %s order by revision desc limit 1", (bill_id,)
    ).fetchone()
    keys = ["id", "registration_number", "registered_on", "title", "kind", "status"]
    keys += ["responsible_committee", "authors", "updated_at"]
    bill = dict(zip(keys, row, strict=True))
    bill["documents"] = [{"id": d[0], "title": d[1], "kind": d[2], "has_text": d[3]} for d in documents]
    bill["change_set"] = change_set[0] if change_set else None
    return bill


def get_change_set(conn: psycopg.Connection, change_set_id: str, revision: int | None) -> ChangeSet | None:
    row = conn.execute(
        "select body from change_set where id = %s and (%s::int is null or revision = %s)"
        " order by revision desc limit 1",
        (change_set_id, revision, revision),
    ).fetchone()
    return ChangeSet.model_validate(row[0]) if row else None


def change_set_reviews(conn: psycopg.Connection, change_set_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "select id, revision, model, mode, status, (result->>'risk_score')::int, created_at, finished_at,"
        " revision < (select max(c.revision) from change_set c where c.id = %s)"
        " from review where change_set_id = %s order by revision desc, created_at desc",
        (change_set_id, change_set_id),
    ).fetchall()
    keys = ["review_id", "revision", "model", "mode", "status", "risk_score", "created_at", "finished_at"]
    keys += ["superseded"]
    return [dict(zip(keys, row, strict=True)) for row in rows]


def list_proposals(conn: psycopg.Connection, author: UUID | None, page: int) -> dict[str, Any]:
    limit, offset = _page(page)
    params = {"author": str(author) if author else None, "limit": limit, "offset": offset}
    latest = """
        select distinct on (c.id) c.id, c.revision, c.body, c.created_at from change_set c
        where c.id like 'manual-%%' order by c.id, c.revision desc
    """
    where = "where (%(author)s::text is null or p.body->'origin'->>'author' = %(author)s)"
    total = conn.execute(f"select count(*) from ({latest}) p {where}", params).fetchone()
    rows = conn.execute(
        f"""
        select p.id, p.revision, p.body->>'title', p.body->>'base_date', p.body->'origin'->>'author',
               m.name, first.created_at, ({_REVIEW_SUMMARY.format(cs="p.id")})
        from ({latest}) p
        left join member m on m.id::text = p.body->'origin'->>'author'
        left join change_set first on first.id = p.id and first.revision = 1
        {where}
        order by first.created_at desc
        limit %(limit)s offset %(offset)s
        """,
        params,
    ).fetchall()
    items = [
        {
            "id": r[0],
            "revision": r[1],
            "title": r[2],
            "base_date": r[3],
            "author": {"id": r[4], "name": r[5]},
            "created_at": r[6],
            "review": r[7],
        }
        for r in rows
    ]
    return {"page": max(page, 1), "page_size": limit, "total": total[0] if total else 0, "items": items}


def review_json(row: Any) -> dict[str, Any]:
    """A `queue.ReviewRow` as GET /reviews/{id} returns it."""
    return {
        "review_id": row.id,
        "change_set_id": row.change_set_id,
        "revision": row.revision,
        "superseded": row.superseded,
        "model": row.model,
        "mode": row.mode,
        "status": row.status,
        "created_at": row.created_at,
        "finished_at": row.finished_at,
        "error": row.error,
        "result": row.result.model_dump(mode="json") if row.result else None,
    }


def list_runs(conn: psycopg.Connection, job: str | None, limit: int) -> list[dict[str, Any]]:
    """The pipeline run log, newest first."""
    rows = conn.execute(
        "select id, job, started_at, finished_at, stats, error from pipeline_run"
        " where (%s::text is null or job = %s) order by id desc limit %s",
        (job, job, limit),
    ).fetchall()
    keys = ["id", "job", "started_at", "finished_at", "stats", "error"]
    return [dict(zip(keys, row, strict=True)) for row in rows]
