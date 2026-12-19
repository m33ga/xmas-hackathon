"""`PostgresStore` must answer like `MemoryStore`: the same corpus fixture, loaded into Postgres, gives the
same tool results. Everything runs in one transaction that is rolled back, so a database holding the real
Criminal Code is left as it was."""

from collections.abc import Callable, Iterator
from datetime import date
from typing import Any

import psycopg
import pytest

from coliziune.db import apply_migrations, connect
from coliziune.tools.citing import who_cites
from coliziune.tools.errors import ProvisionNotFound
from coliziune.tools.lookup import get_provision
from coliziune.tools.postgres import PostgresStore
from coliziune.tools.store import FIXTURE_CORPUS_PATH
from tests.tools.examples import BASE, TODAY, fixture_store

pytestmark = pytest.mark.integration

NEW_IDS = ["md/cp/art-999", "md/cp/art-326/alin-4", "md/cp/art-60/alin-9"]
"""Ids the corpus fixture does not have: unknown, and new units inside known articles."""
IDS = sorted(fixture_store().provisions) + NEW_IDS


def _empty_criminal_code(conn: psycopg.Connection) -> None:
    ids = "select id from provision where act_id = 'cp'"
    conn.execute(f"delete from chunk where provision_id in ({ids})")
    conn.execute(f"delete from reference where from_provision in ({ids}) or to_provision in ({ids})")
    conn.execute(f"delete from provision_version where provision_id in ({ids})")
    conn.execute("delete from provision where act_id = 'cp'")
    conn.execute("delete from act where id = 'cp'")


@pytest.fixture(scope="module")
def conn() -> Iterator[psycopg.Connection]:
    sql = FIXTURE_CORPUS_PATH.read_text(encoding="utf-8")
    body = "\n".join(line for line in sql.splitlines() if line.strip().lower() not in ("begin;", "commit;"))
    with connect() as connection:
        apply_migrations(connection)
        connection.commit()
        try:
            _empty_criminal_code(connection)
            connection.execute(body)
            yield connection
        finally:
            connection.rollback()


@pytest.fixture
def store(conn: psycopg.Connection) -> PostgresStore:
    return PostgresStore(conn)


def outcome(tool: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """The tool result, or the not-found message, so a missing provision compares like a result."""
    try:
        return tool(*args, **kwargs)
    except ProvisionNotFound as error:
        return f"not found: {error}"


@pytest.mark.parametrize("pid", IDS)
@pytest.mark.parametrize("as_of", [TODAY, date(2009, 4, 13)], ids=["today", "before-2009"])
def test_get_provision_matches_the_memory_store(store: PostgresStore, pid: str, as_of: date):
    assert outcome(get_provision, store, pid, as_of) == outcome(get_provision, fixture_store(), pid, as_of)


@pytest.mark.parametrize("pid", IDS)
def test_who_cites_matches_the_memory_store(store: PostgresStore, pid: str):
    assert outcome(who_cites, store, pid, TODAY) == outcome(who_cites, fixture_store(), pid, TODAY)


def test_children_follow_the_order_of_the_law(store: PostgresStore):
    assert [p.id for p in store.children("md/cp/art-95")] == [
        "md/cp/art-95/alin-1",
        "md/cp/art-95/alin-2",
        "md/cp/art-95/alin-4",
    ]


@pytest.mark.parametrize(
    ("as_of", "text"),
    [
        pytest.param(BASE, "old", id="first-day"),
        pytest.param(date(2011, 12, 31), "old", id="day-before-valid-to"),
        pytest.param(date(2012, 1, 1), "new", id="valid-to-is-the-next-start"),
        pytest.param(TODAY, "new", id="in-force"),
    ],
)
def test_version_at_picks_the_version_in_force(conn: psycopg.Connection, as_of: date, text: str):
    pid = "md/cp/art-326/alin-1"
    with conn.transaction(force_rollback=True):
        conn.execute(
            "update provision_version set valid_to = '2012-01-01', text = 'old' where provision_id = %s",
            (pid,),
        )
        conn.execute(
            "insert into provision_version (provision_id, valid_from, text, content_hash)"
            " values (%s, '2012-01-01', 'new', 'h')",
            (pid,),
        )

        version = PostgresStore(conn).version_at(pid, as_of)

    assert version is not None
    assert version.text == text
