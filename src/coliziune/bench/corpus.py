"""The corpus snapshot the golden set is labelled on.

`export_corpus` writes the corpus tables of contract 2 (act, provision, provision_version, reference) from
Postgres as a SQL file of inserts, in the format of `tests/fixtures/corpus/cp-sample.sql`. The tool server
serves such a file from memory (`coliziune tools serve --fake --corpus FILE`), so a benchmark run needs
neither Postgres nor an embedding server, and anyone can repeat it on the same corpus.

`CorpusTables` loads such a file into SQLite for the golden set builder. The benchmark never imports
`coliziune.tools` (docs/architecture rules): runs measure through the harness and MCP, and the builder
reads the rows itself.
"""

import hashlib
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import psycopg

TABLES = """
create table source_document (sha256 primary key, source, url, retrieved_at, media_type, path);
create table act (
  id primary key, kind, number, adopted_on, published_on, in_force_on, gazette_ref, title, source_sha256
);
create table provision (id primary key, act_id, parent_id, ordinal, heading);
create table provision_version (
  provision_id, valid_from, valid_to, text, amended_by, content_hash, primary key (provision_id, valid_from)
);
create table reference (from_provision, from_valid_from, to_provision, citation);
"""

_EXPORTS: tuple[tuple[str, tuple[str, ...], str], ...] = (
    (
        "act",
        ("id", "kind", "number", "adopted_on", "published_on", "in_force_on", "gazette_ref", "title"),
        "order by id",
    ),
    ("provision", ("id", "act_id", "parent_id", "ordinal", "heading"), "order by id"),
    (
        "provision_version",
        ("provision_id", "valid_from", "valid_to", "text", "amended_by", "content_hash"),
        "order by provision_id, valid_from",
    ),
    (
        "reference",
        ("from_provision", "from_valid_from", "to_provision", "citation"),
        "order by from_provision, from_valid_from, to_provision, citation",
    ),
)
_ROWS_PER_INSERT = 200


def export_corpus(conn: psycopg.Connection, out: Path, header: Sequence[str] = ()) -> dict[str, int]:
    """Write the corpus tables as SQL inserts, in a stable order. Returns rows written per table."""
    lines = [f"-- {line}" for line in header]
    lines.append("begin;")
    counts: dict[str, int] = {}
    for table, columns, order in _EXPORTS:
        rows = conn.execute(f"select {', '.join(columns)} from {table} {order}").fetchall()
        counts[table] = len(rows)
        for start in range(0, len(rows), _ROWS_PER_INSERT):
            chunk = rows[start : start + _ROWS_PER_INSERT]
            values = ",\n".join("  (" + ", ".join(_literal(v) for v in row) + ")" for row in chunk)
            lines.append(f"insert into {table} ({', '.join(columns)}) values\n{values};")
    lines.append("commit;")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return counts


def _literal(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, date):
        return f"'{value.isoformat()}'"
    return "'" + str(value).replace("'", "''") + "'"


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass(frozen=True, slots=True)
class Version:
    provision_id: str
    valid_from: date
    valid_to: date | None
    text: str

    @property
    def version_id(self) -> str:
        return f"{self.provision_id}@{self.valid_from.isoformat()}"


@dataclass(frozen=True, slots=True)
class Citation:
    """One row of `reference`: `from_provision` (that version) cites `to_provision` as `citation`."""

    from_provision: str
    from_valid_from: date
    to_provision: str
    citation: str


class CorpusTables:
    """A corpus SQL file loaded into SQLite, read by the golden set builder."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.sha256 = file_sha256(path)
        self._db = sqlite3.connect(":memory:")
        self._db.executescript(TABLES)
        self._db.executescript(path.read_text(encoding="utf-8"))

    def close(self) -> None:
        self._db.close()

    def exists(self, provision_id: str) -> bool:
        return (
            self._db.execute("select 1 from provision where id = ?", (provision_id,)).fetchone() is not None
        )

    def children(self, provision_id: str) -> list[str]:
        rows = self._db.execute(
            "select id from provision where parent_id = ? order by ordinal", (provision_id,)
        )
        return [row[0] for row in rows]

    def heading(self, provision_id: str) -> str | None:
        row = self._db.execute("select heading from provision where id = ?", (provision_id,)).fetchone()
        return row[0] if row else None

    def version_at(self, provision_id: str, as_of: date) -> Version | None:
        """The version in force on `as_of`; None when the provision is absent or repealed then."""
        row = self._db.execute(
            "select provision_id, valid_from, valid_to, text from provision_version"
            " where provision_id = ? and valid_from <= ? and (valid_to is null or valid_to > ?)"
            " order by valid_from desc limit 1",
            (provision_id, as_of.isoformat(), as_of.isoformat()),
        ).fetchone()
        if row is None or not row[3]:
            return None
        return Version(row[0], date.fromisoformat(row[1]), _date(row[2]), row[3])

    def versions_in_force(self, as_of: date, prefix: str = "md/") -> list[Version]:
        """Every version in force on `as_of` whose provision id starts with `prefix`, in id order."""
        rows = self._db.execute(
            "select provision_id, valid_from, valid_to, text from provision_version"
            " where provision_id like ? and valid_from <= ? and (valid_to is null or valid_to > ?)"
            " and text != '' order by provision_id",
            (prefix + "%", as_of.isoformat(), as_of.isoformat()),
        )
        return [Version(r[0], date.fromisoformat(r[1]), _date(r[2]), r[3]) for r in rows]

    def citations(self, as_of: date) -> list[Citation]:
        """References made by versions in force on `as_of`."""
        rows = self._db.execute(
            "select r.from_provision, r.from_valid_from, r.to_provision, r.citation from reference r"
            " join provision_version v"
            " on v.provision_id = r.from_provision and v.valid_from = r.from_valid_from"
            " where v.valid_from <= ? and (v.valid_to is null or v.valid_to > ?)"
            " order by r.from_provision, r.to_provision",
            (as_of.isoformat(), as_of.isoformat()),
        )
        return [Citation(r[0], date.fromisoformat(r[1]), r[2], r[3]) for r in rows]

    def citing(self, provision_id: str, as_of: date) -> list[Citation]:
        """References in force that point at the provision or a unit inside it, from outside it."""
        inside = provision_id + "/"
        return [
            c
            for c in self.citations(as_of)
            if (c.to_provision == provision_id or c.to_provision.startswith(inside))
            and not (c.from_provision == provision_id or c.from_provision.startswith(inside))
        ]


def _date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def sorted_unique(values: Iterable[str]) -> list[str]:
    return sorted(set(values))
