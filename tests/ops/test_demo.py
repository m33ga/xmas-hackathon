import pytest

from coliziune.ops.demo import DemoError, new_text


def test_new_text_sets_the_prison_term_in_either_spelling():
    old = "se pedepsește cu amendă sau cu închisoare de pînă la 2 ani."
    assert new_text(old, 6) == "se pedepsește cu amendă sau cu închisoare de până la 6 ani."
    assert new_text("cu închisoare de până la 3 ani.", 1) == "cu închisoare de până la 1 an."


def test_new_text_needs_a_prison_term():
    with pytest.raises(DemoError):
        new_text("se pedepsește cu amendă.", 4)


@pytest.mark.integration
def test_seed_demo_creates_once_and_then_only_reports() -> None:
    from coliziune.db import connect
    from coliziune.db.migrate import apply_migrations
    from coliziune.ops.demo import seed
    from tests.tools.test_postgres_store import FIXTURE_CORPUS_PATH, _empty_criminal_code

    sql = FIXTURE_CORPUS_PATH.read_text(encoding="utf-8")
    body = "\n".join(line for line in sql.splitlines() if line.strip().lower() not in ("begin;", "commit;"))
    with connect() as conn:
        apply_migrations(conn)
        conn.commit()
        try:
            _empty_criminal_code(conn)
            conn.execute(body)
            conn.execute(
                "insert into provision (id, act_id, parent_id, ordinal) values"
                " ('md/cp/art-186', 'cp', null, 186), ('md/cp/art-186/alin-1', 'cp', 'md/cp/art-186', 1)"
            )
            conn.execute(
                "insert into provision_version (provision_id, valid_from, text, content_hash) values"
                " ('md/cp/art-186/alin-1', '2009-04-14', %s, 'test')",
                ("(1) Furtul se pedepsește cu amendă sau cu închisoare de pînă la 3 ani.",),
            )
            first = seed(conn, "fake-native")
            assert sum("token:" in line for line in first) == 2
            assert sum(line.strip().startswith("review") and "queued" in line for line in first) == 2
            again = seed(conn, "fake-native")
            assert not any("token:" in line for line in again)
            assert sum(line.endswith(" exists") for line in again if line.startswith("proposal")) == 2
            texts = conn.execute(
                "select body->'ops'->0->>'text' from change_set where id like 'manual-%%'"
                " and body->>'title' like 'Pedeaps%%' order by body->>'title'"
            ).fetchall()
            assert any("până la 6 ani" in (t or "") for (t,) in texts)
        finally:
            conn.rollback()
