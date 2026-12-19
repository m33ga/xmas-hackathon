"""`CurrentText` over the corpus tables: `from_edits` checks proposal edits against the law in the database.

Reads `provision_version` (contract 2) only. A repealed unit has a version with empty text: it does not
exist from that date on, but the repeal is still its latest version, so an edit made before it is stale.
"""

from datetime import date

import psycopg

from coliziune.amendments.proposals import TextVersion


class PostgresText:
    """`CurrentText` backed by `provision_version`."""

    def __init__(self, conn: psycopg.Connection) -> None:
        self._conn = conn

    def version_at(self, provision_id: str, on: date) -> TextVersion | None:
        """The version in force on `on`; None when the unit does not exist or is repealed then."""
        row = self._conn.execute(
            "select valid_from, text from provision_version"
            " where provision_id = %s and valid_from <= %s and (valid_to is null or valid_to > %s)"
            " order by valid_from desc limit 1",
            (provision_id, on, on),
        ).fetchone()
        if row is None or not row[1].strip():
            return None
        return TextVersion(row[0], row[1])

    def latest(self, provision_id: str) -> TextVersion | None:
        """The newest version, a repeal included; None when the unit never existed."""
        row = self._conn.execute(
            "select valid_from, text from provision_version where provision_id = %s"
            " order by valid_from desc limit 1",
            (provision_id,),
        ).fetchone()
        return TextVersion(row[0], row[1]) if row else None
