"""`Store` over the corpus tables in Postgres (contract 2), for the real tool server.

Reads `provision`, `provision_version`, `reference` and `chunk` (written by workstream 1) and
`change_set` (written by workstream 2). Lookups
answer like `MemoryStore` over the same rows: `tests/tools/test_postgres_store.py` checks both on the
corpus fixture. Search reads the chunk index (one chunk per alineat, or per article without alineate),
so it finds alineate where the in-memory search finds every unit. Semantic search embeds the query with
the same model as the chunks (`coliziune.embeddings`) and ranks chunks by cosine distance (pgvector).
"""

from datetime import date
from typing import Any

import psycopg

from coliziune.contracts import ActSummary, ChangeSet, ProvisionVersion
from coliziune.embeddings import Embedder, EmbeddingError, as_pgvector
from coliziune.tools import fulltext
from coliziune.tools.errors import SearchUnavailable
from coliziune.tools.store import Provision, Reference, TextMatch, enclosing_ids

_PROVISION = "select id, act_id, parent_id, ordinal, heading from provision"
_VERSION = "select provision_id, valid_from, valid_to, text, amended_by, content_hash from provision_version"
_VERSION_COLUMNS_OF_V = "v.provision_id, v.valid_from, v.valid_to, v.text, v.amended_by, v.content_hash"
_IN_FORCE = (
    "join provision_version v on v.provision_id = c.provision_id and v.valid_from = c.valid_from"
    " join provision p on p.id = c.provision_id"
    " where v.valid_from <= %(as_of)s and (v.valid_to is null or v.valid_to > %(as_of)s)"
    " and (%(act)s::text is null or p.act_id = %(act)s)"
)
"""Chunks of the versions in force on `as_of`, of one act or of all."""
_ANY_WORD = "replace(plainto_tsquery('ro_unaccent', ro_fold(%(query)s))::text, '&', '|')::tsquery"
"""The query's words joined with OR: `plainto_tsquery` joins them with AND."""


class PostgresStore:
    """The corpus in Postgres, read through one connection.

    `embedder` embeds semantic search queries; it must be the model that embedded the chunks. Without
    one, only `search_semantic` is unavailable.
    """

    def __init__(
        self,
        conn: psycopg.Connection,
        embedder: Embedder | None = None,
        benchmark_changes: dict[str, list[ChangeSet]] | None = None,
    ) -> None:
        self._conn = conn
        self._embedder = embedder
        self._benchmark_changes = benchmark_changes or {}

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

    def list_acts(self, kind: str | None) -> list[ActSummary]:
        """The acts in the corpus, of one kind or all, with their number of provisions, by id."""
        rows = self._conn.execute(
            "select a.id, a.kind, a.title, a.in_force_on, count(p.id) from act a"
            " left join provision p on p.act_id = a.id"
            " where %(kind)s::text is null or a.kind = %(kind)s"
            " group by a.id order by a.id",
            {"kind": kind},
        )
        return [ActSummary(id=i, kind=k, title=t, in_force_on=f, provisions=n) for i, k, t, f, n in rows]

    def history(self, provision_id: str) -> list[ProvisionVersion]:
        """Every version of a provision, oldest first; empty when the corpus does not have it."""
        rows = self._conn.execute(f"{_VERSION} where provision_id = %s order by valid_from", (provision_id,))
        return [_version(row) for row in rows]

    def definition_candidates(self, as_of: date, act: str | None) -> list[ProvisionVersion]:
        """Versions in force whose text uses a defining verb."""
        rows = self._conn.execute(
            f"""
            select {_VERSION_COLUMNS_OF_V}
            from provision_version v
            join provision p on p.id = v.provision_id
            where v.valid_from <= %(as_of)s and (v.valid_to is null or v.valid_to > %(as_of)s)
              and (%(act)s::text is null or p.act_id = %(act)s)
              and unaccent(ro_fold(lower(v.text))) ~ '\\mse (inteleg|intelege|considera)\\M'
            order by p.act_id, v.provision_id
            """,
            {"as_of": as_of, "act": act},
        ).fetchall()
        return [_version(row) for row in rows]

    def versions_mentioning(self, stems: list[str], as_of: date, act: str | None) -> list[ProvisionVersion]:
        """Versions in force whose folded text contains every stem."""
        rows = self._conn.execute(
            f"""
            select {_VERSION_COLUMNS_OF_V}
            from provision_version v
            join provision p on p.id = v.provision_id
            where v.valid_from <= %(as_of)s and (v.valid_to is null or v.valid_to > %(as_of)s)
              and (%(act)s::text is null or p.act_id = %(act)s)
              and unaccent(ro_fold(lower(v.text))) like all (%(patterns)s)
            order by p.act_id, v.provision_id
            """,
            {"as_of": as_of, "act": act, "patterns": [f"%{stem}%" for stem in stems]},
        ).fetchall()
        return [_version(row) for row in rows]

    def references_around(self, provision_id: str) -> list[Reference]:
        """References whose target is the provision, a unit around it or a unit inside it."""
        rows = self._conn.execute(
            "select from_provision, from_valid_from, to_provision, citation from reference"
            " where to_provision = any(%s) or starts_with(to_provision, %s)"
            " order by from_provision, from_valid_from, to_provision",
            (enclosing_ids(provision_id), provision_id + "/"),
        )
        return [Reference(*row) for row in rows]

    def change_set(self, change_set_id: str, revision: int | None = None) -> ChangeSet | None:
        """A stored change set (table `change_set`): the given revision, or the latest one."""
        if change_set_id in self._benchmark_changes:
            return next(
                (
                    c
                    for c in self._benchmark_changes[change_set_id]
                    if revision is None or c.revision == revision
                ),
                None,
            )
        row = self._conn.execute(
            "select body from change_set where id = %s and (%s::int is null or revision = %s)"
            " order by revision desc limit 1",
            (change_set_id, revision, revision),
        ).fetchone()
        return ChangeSet.model_validate(row[0]) if row else None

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
            {_IN_FORCE}
              and numnode(q.words) > 0 and c.tsv @@ q.words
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
        """The chunks of the versions in force on `as_of` closest to the query's embedding, closest first.

        The score is the cosine similarity, from -1 to 1. Matches have no position in the text.
        """
        if not query.strip():
            return []
        vector = as_pgvector(self._embed(query))
        rows = self._conn.execute(
            f"""
            select {_VERSION_COLUMNS_OF_V}, 1 - (c.embedding <=> %(vector)s::vector) as score
            from chunk c
            {_IN_FORCE}
            order by c.embedding <=> %(vector)s::vector, c.provision_id
            limit %(limit)s
            """,
            {"vector": vector, "as_of": as_of, "act": act, "limit": limit},
        ).fetchall()
        return [
            TextMatch(version=_version(tuple(columns)), score=float(score), start=-1, end=-1)
            for *columns, score in rows
        ]

    def _embed(self, query: str) -> list[float]:
        if self._embedder is None:
            raise SearchUnavailable("semantic search is not configured: no embedding model")
        try:
            [vector] = self._embedder.embed([query])
        except EmbeddingError as error:
            raise SearchUnavailable(f"semantic search unavailable: {error}") from error
        return vector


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
