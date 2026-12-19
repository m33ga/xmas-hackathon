"""Integration tests run in their own database, so they never touch a developer's corpus.

When the session collects an integration test, a uniquely named database is created on the server that
DATABASE_URL points to, migrated, and dropped at the end. DATABASE_URL is pointed at it for the session,
so the code under test, and every `coliziune` process a test starts, use it too. Parallel runs get
different databases.
"""

import os
import uuid
from collections.abc import Iterator
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from psycopg import sql

from coliziune.db.connection import database_url
from coliziune.db.migrate import apply_migrations

PREFIX = "coliziune_test_"


def with_database(url: str, name: str) -> str:
    """The same server URL with another database name."""
    parts = urlsplit(url)
    if parts.scheme not in ("postgres", "postgresql"):
        raise ValueError(f"DATABASE_URL must be a postgresql:// URL for the tests, not {url!r}")
    return urlunsplit(parts._replace(path=f"/{name}"))


@pytest.fixture(scope="session", autouse=True)
def isolated_database(request: pytest.FixtureRequest) -> Iterator[str | None]:
    if not any(item.get_closest_marker("integration") for item in request.session.items):
        yield None
        return
    server = database_url()
    name = f"{PREFIX}{os.getpid()}_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(server, autocommit=True) as admin:
        admin.execute(sql.SQL("create database {}").format(sql.Identifier(name)))
    url = with_database(server, name)
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    try:
        with psycopg.connect(url, autocommit=True) as conn:
            apply_migrations(conn)
        yield url
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
        with psycopg.connect(server, autocommit=True) as admin:
            admin.execute(sql.SQL("drop database if exists {} with (force)").format(sql.Identifier(name)))
