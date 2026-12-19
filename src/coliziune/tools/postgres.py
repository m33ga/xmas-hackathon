"""`Store` over the corpus tables in Postgres (contract 2), for the real tool server.

Reads `provision`, `provision_version`, `reference` and `chunk` only; workstream 1 writes them. Lookups
answer like `MemoryStore` over the same rows: `tests/tools/test_postgres_store.py` checks both on the
corpus fixture. Search reads the chunk index (one chunk per alineat, or per article without alineate),
so it finds alineate where the in-memory search finds every unit.
"""

from datetime import date
from typing import Any

import psycopg

from coliziune.contracts import ProvisionVersion
from coliziune.tools import fulltext
from coliziune.tools.store import Provision, Reference, TextMatch, enclosing_ids

_PROVISION = "select id, act_id, parent_id, ordinal, heading from provision"
_VERSION = "select provision_id, valid_from, valid_to, text, amended_by, content_hash from provision_version"
_VERSION_COLUMNS_OF_V = "v.provision_id, v.valid_from, v.valid_to, v.text, v.amended_by, v.content_hash"
_ANY_WORD = "replace(plainto_tsquery('ro_unaccent', ro_fold(%(query)s))::text, '&', '|')::tsquery"
"""The query's words joined with OR: `plainto_tsquery` joins them with AND."""


class PostgresStore:
    """The corpus in Postgres, read through one connection."""

    def __init__(self, conn: psycopg.Connection) -> None:
        self._conn = conn

    def provision(self, provision_id: str) -> Provision | None:
        """The provision row, or None when the corpus does not have it."""
        row = self._conn.execute(f"{_PROVISION} where id = %s", (provision_id,)).fetchone()
        return Provision(*row) if row else None

    def version_at(self, provision_id: str, as_of: date) -> ProvisionVersion | None:
        """The version in force on `as_of`: from `valid_from` up to the day before `valid_to`."""
        row = self._conn.execute(
            f"{_VERSION} where provision_id = %s and valid_from <= %s and (valid_to is null or valid_to > %s)"
            " order by valid_from desc limit 1",
            (provision_id, as_of, as_of),
        ).fetchone()
        return _version(row) if row else None

    def children(self, provision_id: str) -> list[Provision]:
        """The units directly inside a provision, in the order of the law."""
        rows = self._conn.execute(f"{_PROVISION} where parent_id = %s order by ordinal", (provision_id,))
        return [Provision(*row) for row in rows]

    def references_around(self, provision_id: str) -> list[Reference]:
        """References whose target is the provision, a unit around it or a unit inside it."""
        rows = self._conn.execute(
            "select from_provision, from_valid_from, to_provision, citation from reference"
            " where to_provision = any(%s) or starts_with(to_provision, %s)"
            " order by from_provision, from_valid_from, to_provision",
            (enclosing_ids(provision_id), provision_id + "/"),
        )
        return [Reference(*row) for row in rows]

    def search_text(self, query: str, as_of: date, act: str | None, limit: int) -> list[TextMatch]:
        """Full-text search over the chunks of the versions in force on `as_of`, best first.

        The chunk text carries its law, units and heading, so heading words match too. Query words are
        joined with OR, not AND: the harness sends whole paragraphs, and `ts_rank` puts the chunks that
        share more of their words first. `ro_fold` and `ro_unaccent` make "pînă" and "până" match.
        """
        rows = self._conn.execute(
            f"""
            with q as (select {_ANY_WORD} as words)
            select {_VERSION_COLUMNS_OF_V}, ts_rank(c.tsv, q.words) as score
            from q
            cross join chunk c
            join provision_version v on v.provision_id = c.provision_id and v.valid_from = c.valid_from
            join provision p on p.id = c.provision_id
            where numnode(q.words) > 0 and c.tsv @@ q.words
              and v.valid_from <= %(as_of)s and (v.valid_to is null or v.valid_to > %(as_of)s)
              and (%(act)s::text is null or p.act_id = %(act)s)
            order by score desc, c.provision_id
            limit %(limit)s
            """,
            {"query": query, "as_of": as_of, "act": act, "limit": limit},
        ).fetchall()
        stems = fulltext.query_stems(query)
        matches = []
        for *columns, score in rows:
            version = _version(tuple(columns))
            span = fulltext.find(stems, None, version.text)
            start, end = (span.start, span.end) if span else (-1, -1)
            matches.append(TextMatch(version=version, score=float(score), start=start, end=end))
        return matches

    def search_semantic(self, query: str, as_of: date, act: str | None, limit: int) -> list[TextMatch]:
        raise NotImplementedError("semantic search over Postgres needs the chunk embeddings; not built yet")


def _version(row: tuple[Any, ...]) -> ProvisionVersion:
    provision_id, valid_from, valid_to, text, amended_by, content_hash = row
    return ProvisionVersion(
        provision_id=provision_id,
        valid_from=valid_from,
        valid_to=valid_to,
        text=text,
        amended_by=amended_by,
        content_hash=content_hash,
    )
