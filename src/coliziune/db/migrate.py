"""Applies numbered SQL files from db/migrations once each, in order."""

import logging
from pathlib import Path

import psycopg

log = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "db" / "migrations"

_LEDGER = """
create table if not exists schema_migration (
  name        text primary key,
  applied_at  timestamptz not null default now()
)
"""


def migration_files(directory: Path = MIGRATIONS_DIR) -> list[Path]:
    return sorted(directory.glob("[0-9][0-9][0-9][0-9]_*.sql"))


def pending_migrations(conn: psycopg.Connection, directory: Path = MIGRATIONS_DIR) -> list[Path]:
    conn.execute(_LEDGER)
    applied = {row[0] for row in conn.execute("select name from schema_migration")}
    return [path for path in migration_files(directory) if path.name not in applied]


def apply_migrations(conn: psycopg.Connection, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """Applies each pending migration in its own transaction. Returns the names applied."""
    applied: list[str] = []
    for path in pending_migrations(conn, directory):
        with conn.transaction():
            conn.execute(path.read_text(encoding="utf-8"))
            conn.execute("insert into schema_migration (name) values (%s)", (path.name,))
        log.info("applied migration %s", path.name)
        applied.append(path.name)
    return applied
