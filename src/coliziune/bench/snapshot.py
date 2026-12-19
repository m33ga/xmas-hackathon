"""Fingerprint the exact local evidence and retrieval index, without exporting legal text."""

import hashlib
import json
from collections.abc import Iterable
from typing import Any

import psycopg

# Explicit stable row order; no machine-specific IDs, paths, timestamps or member data.
QUERIES = {
    "acts": "select id, kind, number, adopted_on, published_on, in_force_on, gazette_ref, title, "
    'source_sha256 from act order by id collate "C"',
    "provisions": 'select id, act_id, parent_id, ordinal, heading from provision order by id collate "C"',
    "versions": "select provision_id, valid_from, valid_to, text, amended_by, content_hash "
    'from provision_version order by provision_id collate "C", valid_from',
    "references": "select from_provision, from_valid_from, to_provision, citation from reference "
    'order by from_provision collate "C", from_valid_from, to_provision collate "C", citation collate "C"',
    "chunks": "select provision_id, valid_from, text, tsv::text, embedding::text from chunk "
    'order by provision_id collate "C", valid_from',
}


def fingerprint_rows(tables: Iterable[tuple[str, Iterable[Any]]]) -> tuple[str, dict[str, int]]:
    digest = hashlib.sha256(b"coliziune-corpus-v1\n")
    counts: dict[str, int] = {}
    for name, rows in tables:
        digest.update(json.dumps(name).encode() + b"\n")
        counts[name] = 0
        for row in rows:
            digest.update(json.dumps(row, ensure_ascii=False, default=str, separators=(",", ":")).encode())
            digest.update(b"\n")
            counts[name] += 1
    return "sha256:" + digest.hexdigest(), counts


def fingerprint_corpus(conn: psycopg.Connection) -> tuple[str, dict[str, int]]:
    """Read a consistent corpus in a repeatable-read, read-only transaction."""
    with conn.transaction():
        conn.execute("set transaction isolation level repeatable read read only")

        def tables():
            # A fresh named cursor is required for each query; stream rows to bound memory.
            for name, query in QUERIES.items():
                with conn.cursor(name=f"benchmark_{name}") as table_cursor:
                    table_cursor.execute(query)
                    yield name, table_cursor

        return fingerprint_rows(tables())
