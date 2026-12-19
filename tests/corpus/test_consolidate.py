"""Which parts of a law amend the code, and a replay stored in the corpus tables."""

from datetime import date

import pytest

from coliziune.contracts import AmendmentOp, Position, Unparsed
from coliziune.corpus.consolidate import Law, amending_parts, law_changes, replay_laws, store_replay
from coliziune.corpus.in_force import InForce
from coliziune.corpus.parse import Provision
from coliziune.corpus.store import ActRecord, replace_act
from coliziune.db import apply_migrations, connect

DASH = "–"  # noqa: RUF001 (the en dash after `Art. I.`, as printed)
LAW = (
    f"Art. I. {DASH} Codul penal al Republicii Moldova nr. 985-XV din 18 aprilie 2002"
    " se modifică după cum urmează:\n"
    "1. Articolul 16 alineatul (2) va avea următorul cuprins:\n"
    "„(2) Infracțiuni ușoare se consideră faptele pentru care legea penală prevede pedeapsa maximă de pînă"
    " la 2 ani.”\n"
    "2. Articolul 60 se abrogă.\n"
    f"Art. II. {DASH} Codul de procedură penală nr. 122-XV din 14 martie 2003 se modifică după cum urmează:\n"
    "1. Articolul 5 se abrogă.\n"
    f"Art. III. {DASH} Prezenta lege intră în vigoare la data publicării.\n"
)


def test_only_the_articles_amending_the_code_are_read() -> None:
    parts = amending_parts(LAW, "cp")
    assert len(parts) == 1 and parts[0].startswith("Art. I.")
    ops, unparsed = law_changes(LAW, "lege-2012-1", "cp")
    assert [(o.op, o.target) for o in ops] == [("replace", "md/cp/art-16/alin-2"), ("repeal", "md/cp/art-60")]
    assert unparsed == []
    assert amending_parts("Parlamentul adoptă prezenta lege. Articolul 1. Text.", "cp") == []


BASE = [
    Provision("md/cp/art-16", None, 16, "Clasificarea", "Articolul 16. Clasificarea\n(1) a\n(2) b", ""),
    Provision("md/cp/art-16/alin-1", "md/cp/art-16", 1, None, "(1) a", "(1) a"),
    Provision("md/cp/art-16/alin-2", "md/cp/art-16", 2, None, "(2) b", "(2) b"),
    Provision("md/cp/art-60", None, 60, "Prescripția", "Articolul 60. Prescripția\nText.", "Text."),
]
BASE_DAY, LAW_DAY = date(2009, 4, 14), date(2012, 2, 3)


def op(kind: str, target: str, text: str | None = None, after: str | None = None) -> AmendmentOp:
    return AmendmentOp(
        target=target,
        op=kind,
        text=text,
        position=Position(after=after) if after else None,
        confidence="rule",
    )


@pytest.fixture
def conn():
    with connect() as connection:
        apply_migrations(connection)
        connection.commit()
        connection.execute("select 1")  # outer transaction: everything below is rolled back
        act = ActRecord("cp", "code", None, None, None, None, None, "Codul penal", None)
        replace_act(connection, act, BASE, [], BASE_DAY)
        yield connection
        connection.rollback()


@pytest.mark.integration
def test_store_replay_writes_versions_provisions_and_amendments(conn) -> None:
    law = Law(
        act_id="lege-2011-245",
        title="Lege privind modificarea și completarea unor acte legislative",
        adopted_on=date(2011, 12, 2),
        published_on=LAW_DAY,
        gazette_ref="MO25-28/03.02.2012 art.77",
        source_sha256=None,
        in_force=InForce(LAW_DAY, "publication"),
        ops=(
            op("replace", "md/cp/art-16/alin-2", "(2) b nou, potrivit alin. (1)"),
            op("insert", "md/cp/art-16/alin-3", "(3) c", after="md/cp/art-16/alin-2"),
            op("repeal", "md/cp/art-99"),
        ),
        unparsed=(Unparsed(quote="În dispoziția articolului 60 ...", reason="no known formula"),),
    )
    replay = replay_laws("cp", BASE, [law])
    stats = store_replay(conn, "cp", [law], replay)
    assert (stats.ops, stats.applied, stats.not_applied, stats.unparsed) == (3, 2, 1, 1)
    assert stats.reasons == {"target not in force": 1}

    versions = conn.execute(
        "select provision_id, valid_from, valid_to, amended_by, text from provision_version"
        " where provision_id like 'md/cp/art-16%%' order by provision_id, valid_from"
    ).fetchall()
    assert versions == [
        ("md/cp/art-16", BASE_DAY, LAW_DAY, None, "Articolul 16. Clasificarea\n(1) a\n(2) b"),
        (
            "md/cp/art-16",
            LAW_DAY,
            None,
            "lege-2011-245",
            "Articolul 16. Clasificarea\n(1) a\n(2) b nou, potrivit alin. (1)\n(3) c",
        ),
        ("md/cp/art-16/alin-1", BASE_DAY, None, None, "(1) a"),
        ("md/cp/art-16/alin-2", BASE_DAY, LAW_DAY, None, "(2) b"),
        ("md/cp/art-16/alin-2", LAW_DAY, None, "lege-2011-245", "(2) b nou, potrivit alin. (1)"),
        ("md/cp/art-16/alin-3", LAW_DAY, None, "lege-2011-245", "(3) c"),
    ]
    provision = conn.execute(
        "select parent_id, ordinal from provision where id = 'md/cp/art-16/alin-3'"
    ).fetchone()
    assert provision == ("md/cp/art-16", 3)
    act = conn.execute("select kind, in_force_on, gazette_ref from act where id = 'lege-2011-245'").fetchone()
    assert act == ("law", LAW_DAY, "MO25-28/03.02.2012 art.77")
    amendments = conn.execute(
        "select applied, problem from amendment where amending_act = 'lege-2011-245' order by id"
    ).fetchall()
    assert amendments == [
        (True, None),
        (True, None),
        (False, "target not in force: md/cp/art-99"),
        (False, "no known formula"),
    ]
    refs = conn.execute(
        "select from_provision, from_valid_from, to_provision from reference"
        " where from_provision = 'md/cp/art-16/alin-2'"
    ).fetchall()
    assert refs == [("md/cp/art-16/alin-2", LAW_DAY, "md/cp/art-16/alin-1")]
