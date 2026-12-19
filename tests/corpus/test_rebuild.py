"""Storing an act, and the whole Criminal Code rebuilt from its 2009 republication when it is available."""

import re
from datetime import date
from pathlib import Path

import pytest

from coliziune.corpus.links import Reference
from coliziune.corpus.parse import Provision
from coliziune.corpus.rebuild import BASE_TEXTS, MissingSource, rebuild
from coliziune.corpus.store import ActRecord, content_hash, replace_act
from coliziune.db import apply_migrations, connect
from coliziune.sources.raw import RawStore, raw_root

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "corpus" / "cp-sample.sql"
ACT = ActRecord("cp", "code", "985-XV", date(2002, 4, 18), date(2009, 4, 14), None, None, "Codul penal", None)
DAY = date(2009, 4, 14)


@pytest.fixture
def conn():
    with connect() as connection:
        apply_migrations(connection)
        connection.commit()
        # Open the outer transaction now: `replace_act` then runs as a savepoint and the rollback below
        # undoes it. Without it, its own transaction would commit over the developer's corpus.
        connection.execute("select 1")
        yield connection
        connection.rollback()


def _provisions() -> list[Provision]:
    return [
        Provision("md/cp/art-60", None, 60, "Prescripția", "Articolul 60. Prescripția\n(1) a\n(4) b", ""),
        Provision("md/cp/art-60/alin-1", "md/cp/art-60", 1, None, "(1) a", "(1) a"),
        Provision("md/cp/art-60/alin-4", "md/cp/art-60", 2, None, "(4) b", "(4) b"),
    ]


@pytest.mark.integration
def test_replace_act_stores_and_replaces(conn) -> None:
    references = [Reference("md/cp/art-60/alin-4", "md/cp/art-60/alin-1", "alin.(1)")]
    replace_act(conn, ACT, _provisions(), references, DAY)
    replace_act(conn, ACT, _provisions(), references, DAY)  # twice: same rows
    rows = conn.execute(
        "select v.provision_id, v.valid_from, v.text, v.content_hash from provision_version v"
        " join provision p on p.id = v.provision_id where p.act_id = 'cp' order by 1"
    ).fetchall()
    assert [row[0] for row in rows] == ["md/cp/art-60", "md/cp/art-60/alin-1", "md/cp/art-60/alin-4"]
    assert all(row[1] == DAY and row[3] == content_hash(row[2]) for row in rows)
    refs = conn.execute("select from_provision, to_provision, citation from reference").fetchall()
    assert refs == [("md/cp/art-60/alin-4", "md/cp/art-60/alin-1", "alin.(1)")]

    replace_act(conn, ACT, _provisions()[:2], [], DAY)
    count = conn.execute("select count(*) from provision where act_id = 'cp'").fetchone()[0]
    assert count == 2
    assert conn.execute("select count(*) from reference").fetchone()[0] == 0


@pytest.mark.integration
def test_rebuild_needs_the_issue_in_the_raw_store(conn, tmp_path: Path) -> None:
    conn.execute("delete from gazette_issue where id = %s", (BASE_TEXTS["cp"].issue_id,))
    with pytest.raises(MissingSource, match="gazette sync --since 2009-04-14 --until 2009-04-14"):
        rebuild(conn, RawStore(tmp_path), "cp")
    with pytest.raises(ValueError, match="no base text"):
        rebuild(conn, RawStore(tmp_path), "xx")


@pytest.mark.integration
def test_criminal_code_rebuilt_from_the_2009_republication(conn) -> None:
    stored = conn.execute(
        "select d.path from gazette_issue g join source_document d on d.sha256 = g.source_sha256"
        " where g.id = 1510"
    ).fetchone()
    if stored is None or not (raw_root() / stored[0]).exists():
        pytest.skip(
            "issue 1510 not fetched: run `coliziune gazette sync --since 2009-04-14 --until 2009-04-14`"
        )
    stats = rebuild(conn, RawStore(raw_root()), "cp", base_only=True)
    assert stats.problems == []
    assert stats.articles > 400 and stats.provisions > 2000 and stats.references > 300
    texts = dict(conn.execute("select provision_id, text from provision_version").fetchall())
    fixture = re.findall(
        r"\('(md/cp/[^']+)', '2009-04-14', null, '((?:[^']|'')*)', null, '[0-9a-f]{64}'\)",
        FIXTURE.read_text(encoding="utf-8"),
    )
    assert len(fixture) == 43
    for pid, text in fixture:
        assert texts[pid] == text.replace("''", "'"), pid
    cited = conn.execute("select to_provision from reference where from_provision = 'md/cp/art-95/alin-4'")
    assert {row[0] for row in cited} >= {"md/cp/art-60", "md/cp/art-97"}
