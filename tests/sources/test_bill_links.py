"""Adopted bills linked to their laws through the Monitorul reference of the Parliament portal."""

import uuid
from datetime import UTC, date, datetime

import pytest
from psycopg.types.json import Jsonb

from coliziune.db import apply_migrations, connect
from coliziune.sources.monitorul.bill_links import GazetteRef, gazette_ref, law_entry, link_bills

CONTENTS = [
    {"part": 1, "number": 1040, "title": "Decret pentru promulgarea Legii nr. 287", "act_number": "300-X"},
    {
        "part": 1,
        "number": 1041,
        "title": "Lege pentru ratificarea Acordului (nr. 287, 4 decembrie 2026)",
        "act_number": "287",
        "act_date": "2026-12-04",
    },
]


def test_gazette_reference_and_law_entry() -> None:
    assert gazette_ref("Nr. 645-648 din 15.12.2026") == GazetteRef("645-648", date(2026, 12, 15))
    assert gazette_ref("Nr.12 din 3.2.2012").number == "12"
    assert gazette_ref("") is None and gazette_ref(None) is None
    assert law_entry(CONTENTS, "287")["number"] == 1041
    assert law_entry(CONTENTS, "300") is None  # a decree with that number is not the law
    assert law_entry(CONTENTS, "") is None


@pytest.fixture
def conn():
    with connect() as connection:
        apply_migrations(connection)
        connection.commit()
        connection.execute("select 1")  # outer transaction: rolled back below
        yield connection
        connection.rollback()


def _bill(conn, details: dict) -> uuid.UUID:
    bill_id = uuid.uuid4()
    conn.execute(
        "insert into bill (id, title, authors, details, content_hash, updated_at) values (%s, %s, %s, %s,"
        " 'h', now())",
        (bill_id, "Proiectul de lege", Jsonb([]), Jsonb(details)),
    )
    return bill_id


@pytest.mark.integration
def test_published_bills_are_linked_once_their_issue_is_stored(conn) -> None:
    now = datetime(2026, 12, 19, tzinfo=UTC)
    link_bills(conn, now)  # bills a developer has really synced: linked first, counted out below
    base = link_bills(conn, now)
    conn.execute(
        "insert into gazette_issue (id, number, published_on, parts, contents, list_hash, checked_at)"
        " values (99001, '9645-9648', '2099-12-15', '{}', %s, 'x', now())",
        (Jsonb(CONTENTS),),
    )
    published = _bill(
        conn, {"AdoptionNumber": "287", "OfficialGazetteNumber": "Nr. 9645-9648 din 15.12.2099"}
    )
    waiting = _bill(conn, {"AdoptionNumber": "300", "OfficialGazetteNumber": "Nr. 9700 din 20.12.2099"})
    _bill(conn, {"AdoptionNumber": None, "OfficialGazetteNumber": ""})  # not published: ignored

    stats = link_bills(conn, now)
    added = (stats.published - base.published, stats.linked, stats.issue_not_stored - base.issue_not_stored)
    assert added == (2, 1, 1)
    row = conn.execute(
        "select act_id, issue_id, entry, gazette_ref from bill_act where bill_id = %s", (published,)
    )
    assert row.fetchone() == ("lege-2026-287", 99001, 1041, "MO9645-9648/15.12.2099 art.1041")
    assert conn.execute("select count(*) from bill_act where bill_id = %s", (waiting,)).fetchone()[0] == 0

    again = link_bills(conn, now)
    assert (again.linked, again.already - base.already) == (0, 1)
