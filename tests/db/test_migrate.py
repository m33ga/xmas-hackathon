import pytest

from coliziune.db import apply_migrations, connect
from coliziune.db.migrate import migration_files

EXPECTED_TABLES = {
    "source_document",
    "act",
    "provision",
    "provision_version",
    "reference",
    "amendment",
    "chunk",
    "bill",
    "bill_document",
    "change_set",
    "member",
    "review",
    "pipeline_run",
}


def test_migration_files_are_numbered_and_sorted():
    names = [path.name for path in migration_files()]
    assert names, "no migrations found"
    assert names == sorted(names)
    assert names[0] == "0001_init.sql"


@pytest.mark.integration
def test_migrations_apply_and_are_idempotent():
    with connect() as conn:
        apply_migrations(conn)
        assert apply_migrations(conn) == []
        rows = conn.execute("select tablename from pg_tables where schemaname = %s", ("public",))
        tables = {row[0] for row in rows}
        assert tables >= EXPECTED_TABLES
        folded = "to_tsvector('ro_unaccent', ro_fold(%s)) @@ plainto_tsquery('ro_unaccent', ro_fold(%s))"
        row = conn.execute(f"select {folded}", ("pînă", "până")).fetchone()
        assert row[0] is True
