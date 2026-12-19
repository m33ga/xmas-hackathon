"""The backup corpus: reading the State Register's consolidated text, and storing it on top of the corpus."""

from datetime import date
from pathlib import Path

import pytest

from coliziune.amendments.postgres import PostgresText
from coliziune.corpus.links import link
from coliziune.corpus.parse import Provision, parse_code
from coliziune.corpus.snapshot import (
    SNAPSHOTS_DIR,
    MissingSnapshot,
    default_file,
    import_snapshot,
    restore,
    restore_citations,
    to_lines,
)
from coliziune.corpus.store import ActRecord, NewerVersions, replace_act
from coliziune.db import apply_migrations, connect
from coliziune.sources.raw import RawStore

FILE = Path(__file__).resolve().parents[1] / "fixtures" / "snapshots" / "md-cp" / "2019-01-12.md"
TEXT = FILE.read_text(encoding="utf-8")
SNAPSHOT = "registru-2019-985"
IN_FORCE = date(2019, 1, 12)


@pytest.mark.parametrize(
    ("kind", "previous", "digits", "expected"),
    [
        ("art", None, "1", "1"),
        ("art", "10", "101", "10¹"),
        ("art", "10¹", "11", "11"),
        ("art", "326", "3261", "326¹"),
        ("art", "134¹²", "13413", "134¹³"),
        ("art", "326¹", "327", "327"),
        ("art", "152", "155", "155"),
        ("art", "155", "170", "170"),  # after a gap of repealed articles left out of the text
        ("alin", None, "1", "1"),
        ("alin", "1", "11", "1¹"),
        ("alin", "1¹", "2", "2"),
        ("alin", "10", "11", "11"),
        ("alin", "2", "21", "2¹"),
        ("alin", "2", "2", None),
        ("pct", "9", "10", "10"),
    ],
)
def test_restore_reads_lost_superscripts_from_the_numbering(
    kind: str, previous: str | None, digits: str, expected: str | None
) -> None:
    assert restore(kind, previous, digits) == expected


def test_restore_citations_only_splits_numbers_that_are_no_article() -> None:
    articles = {"10", "10¹", "11", "217", "217¹", "217⁴", "326", "326¹"}
    text = "prevăzute la art.101 și 3261, art. 217\u20132174, art.11 alin.(1), art. 2179"
    assert restore_citations(text, articles) == (
        "prevăzute la art.10¹ și 326¹, art. 217\u2013217⁴, art.11 alin.(1), art. 2179"
    )


def test_to_lines_drops_notes_and_marks_headings() -> None:
    lines, problems = to_lines(TEXT)
    assert problems == []
    assert lines[0].text == "Articolul 1. Legea penală a Republicii Moldova"
    assert all(not line.text.startswith("[") for line in lines)
    bold = [line.text for line in lines if line.bold]
    assert "Articolul 10¹. Aplicarea legii penale mai favorabile în cazul pedepselor" in bold
    assert "definitive" in bold  # caption continued on the next line
    assert "INFRACȚIUNI DE CORUPȚIE ÎN DOMENIUL PUBLIC" in bold
    assert "PREȘEDINTELE PARLAMENTULUI Eugenia OSTAPCIUC" in bold
    assert "Articolul 327." in bold
    with pytest.raises(ValueError, match="Articolul 1"):
        to_lines("Republica Moldova\nPARLAMENTUL\n")


def test_snapshot_text_parses_to_contract_ids() -> None:
    lines, _ = to_lines(TEXT)
    parsed = parse_code(lines, "cp")
    assert parsed.problems == []
    by_id = parsed.by_id()
    assert list(by_id) == [
        "md/cp/art-1",
        "md/cp/art-1/alin-1",
        "md/cp/art-1/alin-2",
        "md/cp/art-10",
        "md/cp/art-10/alin-1",
        "md/cp/art-10/alin-2",
        "md/cp/art-10-1",
        "md/cp/art-10-1/alin-1",
        "md/cp/art-11",
        "md/cp/art-325",
        "md/cp/art-325/alin-3",
        "md/cp/art-325/alin-3/lit-a",
        "md/cp/art-325/alin-3/lit-a-1",
        "md/cp/art-325/alin-3/lit-b",
        "md/cp/art-326",
        "md/cp/art-326/alin-1",
        "md/cp/art-326/alin-1-1",
        "md/cp/art-326/alin-2",
        "md/cp/art-326/alin-2/lit-a",
        "md/cp/art-326/alin-2/lit-b",
        "md/cp/art-326-1",
        "md/cp/art-327",
    ]
    assert (
        by_id["md/cp/art-10-1"].heading
        == "Aplicarea legii penale mai favorabile în cazul pedepselor definitive"
    )
    assert by_id["md/cp/art-326/alin-1"].text == (
        "(1) Pretinderea, acceptarea sau primirea de bani de către o persoană care are influență asupra"
        " unei persoane publice,\nse pedepsește cu amendă în mărime de la 2000 la 3000 unități convenționale"
        " sau cu închisoare de pînă la 5 ani."
    )
    assert by_id["md/cp/art-326/alin-1-1"].text.startswith("(1¹) Promisiunea")
    assert by_id["md/cp/art-325/alin-3/lit-a-1"].text.startswith("a¹) în privința")
    assert by_id["md/cp/art-326-1"].text.endswith("închisoare de pînă la 3 ani.")  # signature not included
    assert by_id["md/cp/art-327"].heading is None
    assert by_id["md/cp/art-327"].text == "Articolul 327.\n- exclus"

    targets = {(r.from_provision, r.to_provision) for r in link(parsed.provisions, "cp").references}
    assert ("md/cp/art-11", "md/cp/art-10-1") in targets
    assert ("md/cp/art-11", "md/cp/art-326-1") in targets
    assert ("md/cp/art-326/alin-1-1", "md/cp/art-326/alin-1") in targets
    # Superscripts lost in cited alineate are not restored: `alin. (1) sau (11)` stays as printed.
    assert ("md/cp/art-326/alin-2", "md/cp/art-326/alin-1") in targets


def test_import_needs_the_snapshot_and_its_metadata(tmp_path: Path) -> None:
    text = tmp_path / "2019-01-12.md"
    text.write_text(TEXT, encoding="utf-8")
    with pytest.raises(MissingSnapshot, match=r"2019-01-12\.json"):
        import_snapshot(None, RawStore(tmp_path), "cp", text)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="no snapshot committed"):
        import_snapshot(None, RawStore(tmp_path), "xx")  # type: ignore[arg-type]


def test_the_committed_criminal_code_snapshot_parses_cleanly() -> None:
    file = default_file("cp")
    assert file == SNAPSHOTS_DIR / "md-cp" / "2019-01-12.md"
    lines, problems = to_lines(file.read_text(encoding="utf-8"))
    parsed = parse_code(lines, "cp")
    assert parsed.problems == []
    by_id = parsed.by_id()
    assert "md/cp/art-326-1" in by_id and "md/cp/art-134-13" in by_id
    assert sum(1 for p in parsed.provisions if p.parent_id is None) == 495
    assert len(parsed.provisions) == 2550
    assert problems == ["art. 351: alin 2 (after alin 2) does not follow"]  # the register prints it twice


@pytest.fixture
def conn():
    with connect() as connection:
        apply_migrations(connection)
        connection.commit()
        connection.execute("select 1")  # outer transaction: the rollback below undoes the test's writes
        yield connection
        connection.rollback()


BASE = ActRecord(
    "cp", "code", "985-XV", date(2002, 4, 18), date(2009, 4, 14), None, None, "Codul penal", None
)
BASE_DAY = date(2009, 4, 14)


def _base() -> list[Provision]:
    same = "(1) Legea penală a Republicii Moldova este Codul penal."
    old = "(1) Pretinderea de bani,\nse pedepsește cu închisoare de pînă la 6 ani."
    return [
        Provision("md/cp/art-1", None, 1, "Legea penală", "Articolul 1. Legea penală\n" + same, ""),
        Provision("md/cp/art-1/alin-1", "md/cp/art-1", 1, None, same, same),
        Provision(
            "md/cp/art-326", None, 326, "Coruperea", "Articolul 326. Coruperea\n" + old + "\n(3) x", ""
        ),
        Provision("md/cp/art-326/alin-1", "md/cp/art-326", 1, None, old, old),
        Provision("md/cp/art-326/alin-3", "md/cp/art-326", 2, None, "(3) x", "(3) x"),
    ]


def _versions(conn, provision_id: str) -> list[tuple]:
    return conn.execute(
        "select valid_from, valid_to, amended_by, text = '' from provision_version where provision_id = %s"
        " order by valid_from",
        (provision_id,),
    ).fetchall()


@pytest.mark.integration
def test_import_adds_a_version_on_top_of_the_base_text(conn, tmp_path: Path) -> None:
    replace_act(conn, BASE, _base(), [], BASE_DAY)
    stats = import_snapshot(conn, RawStore(tmp_path), "cp", FILE)

    assert stats.snapshot_act == SNAPSHOT and stats.valid_from == "2019-01-12"
    assert stats.provisions == 22 and stats.added == 18 and stats.unchanged == 1 and stats.changed == 21
    assert stats.repealed == ["md/cp/art-326/alin-3"]
    assert _versions(conn, "md/cp/art-1/alin-1") == [(BASE_DAY, None, None, False)]  # same text: kept
    assert _versions(conn, "md/cp/art-326/alin-1") == [
        (BASE_DAY, IN_FORCE, None, False),
        (IN_FORCE, None, SNAPSHOT, False),
    ]
    assert _versions(conn, "md/cp/art-326/alin-3") == [
        (BASE_DAY, IN_FORCE, None, False),
        (IN_FORCE, None, SNAPSHOT, True),
    ]
    assert _versions(conn, "md/cp/art-326-1") == [(IN_FORCE, None, SNAPSHOT, False)]

    act = conn.execute("select kind, title, source_sha256 from act where id = %s", (SNAPSHOT,)).fetchone()
    assert act[0] == "snapshot" and "State Register" in act[1] and "2019-01-12" in act[1]
    source = conn.execute("select source, url from source_document where sha256 = %s", (act[2],)).fetchone()
    assert source == (
        "registru",
        "https://web.archive.org/web/20190414114732id_/http://lex.justice.md:80/md/331268/",
    )
    assert conn.execute("select title, source_sha256 from act where id = 'cp'").fetchone() == (
        "Codul penal",
        None,
    )

    text = PostgresText(conn)
    assert text.latest("md/cp/art-326/alin-1").valid_from == IN_FORCE
    assert text.version_at("md/cp/art-326/alin-1", date(2015, 1, 1)).text.startswith(
        "(1) Pretinderea de bani"
    )
    assert text.version_at("md/cp/art-326/alin-3", date(2026, 12, 19)) is None

    rows = conn.execute("select count(*) from provision_version").fetchone()[0]
    again = import_snapshot(conn, RawStore(tmp_path), "cp", FILE)  # the same rows again
    assert again.as_dict() == stats.as_dict()
    assert conn.execute("select count(*) from provision_version").fetchone()[0] == rows

    replace_act(conn, BASE, _base(), [], BASE_DAY)  # a rebuild goes back to the base text
    assert _versions(conn, "md/cp/art-326/alin-1") == [(BASE_DAY, None, None, False)]


@pytest.mark.integration
def test_import_without_a_base_text_creates_the_act(conn, tmp_path: Path) -> None:
    replace_act(conn, BASE, [], [], BASE_DAY)  # no provisions of cp stored
    conn.execute("delete from act where id = 'cp'")
    stats = import_snapshot(conn, RawStore(tmp_path), "cp", FILE)
    assert stats.added == stats.provisions == stats.changed == 22 and stats.repealed == []
    assert conn.execute("select title from act where id = 'cp'").fetchone() == (
        "Codul penal al Republicii Moldova",
    )


@pytest.mark.integration
def test_import_refuses_to_go_under_newer_versions(conn, tmp_path: Path) -> None:
    replace_act(conn, BASE, _base(), [], date(2020, 1, 1))
    with pytest.raises(NewerVersions, match="not written by registru-2019-985"):
        import_snapshot(conn, RawStore(tmp_path), "cp", FILE)


DASH = "–"  # noqa: RUF001 (the en dash after `Art. I.`, as printed)
LAW_DAY = date(2023, 3, 1)
LAW = (
    f"Art. I. {DASH} Codul penal al Republicii Moldova nr. 985-XV din 18 aprilie 2002"
    " se modifică după cum urmează:\n"
    "1. Articolul 326 alineatul (1¹) va avea următorul cuprins:\n"
    "„(1¹) Promisiunea, oferirea sau darea de bani se pedepsește cu amendă.”\n"
    "2. Articolul 10 se abrogă.\n"
)


def _store_law(conn, law_id: str, published_on: date, text: str) -> None:
    conn.execute(
        "insert into source_document (sha256, source, url, retrieved_at, media_type, path)"
        " values ('test-law', 'test', 'test://law', now(), 'application/pdf', 'x.pdf')"
        " on conflict (sha256) do nothing"
    )
    conn.execute(
        "insert into gazette_issue (id, number, published_on, parts, contents, list_hash, source_sha256,"
        " checked_at) values (9099002, '1-2', %s, '{}', '[]'::jsonb, 'h', 'test-law', now())",
        (published_on,),
    )
    conn.execute(
        "insert into gazette_act (issue_id, entry, act_id, title, adopted_on, pages, codes, text,"
        " extracted_at)"
        " values (9099002, 1, %s, 'Lege pentru modificarea Codului penal', null, '{1}', '{cp}', %s, now())",
        (law_id, text),
    )


@pytest.mark.integration
def test_replay_applies_the_later_laws_on_top_of_the_snapshot(conn, tmp_path: Path) -> None:
    replace_act(conn, BASE, _base(), [], BASE_DAY)
    _store_law(conn, "lege-2023-7", LAW_DAY, LAW)
    stats = import_snapshot(conn, RawStore(tmp_path), "cp", FILE, replay=True)

    assert stats.consolidation["laws"] == 1 and stats.consolidation["applied"] == 2
    assert _versions(conn, "md/cp/art-326/alin-1-1") == [
        (IN_FORCE, LAW_DAY, SNAPSHOT, False),
        (LAW_DAY, None, "lege-2023-7", False),
    ]
    assert _versions(conn, "md/cp/art-10") == [
        (IN_FORCE, LAW_DAY, SNAPSHOT, False),
        (LAW_DAY, None, "lege-2023-7", True),
    ]
    text = PostgresText(conn)
    assert text.latest("md/cp/art-326/alin-1-1").text.endswith("se pedepsește cu amendă.")
    assert text.version_at("md/cp/art-326/alin-1-1", date(2020, 1, 1)).text.startswith("(1¹) Promisiunea")

    rows = conn.execute("select count(*) from provision_version").fetchone()[0]
    again = import_snapshot(conn, RawStore(tmp_path), "cp", FILE, replay=True)  # replaces its own replay
    assert again.as_dict() == stats.as_dict()
    assert conn.execute("select count(*) from provision_version").fetchone()[0] == rows
    with pytest.raises(NewerVersions, match="not written by registru-2019-985"):
        import_snapshot(conn, RawStore(tmp_path), "cp", FILE)  # without the replay: laws are newer


@pytest.mark.integration
def test_replay_refuses_when_laws_before_the_snapshot_were_replayed(conn, tmp_path: Path) -> None:
    replace_act(conn, BASE, _base(), [], BASE_DAY)
    conn.execute(
        "insert into act (id, kind, title) values ('lege-2012-1', 'law', 'Lege') on conflict (id) do nothing"
    )
    conn.execute(
        "update provision_version set valid_to = '2012-02-03' where provision_id = 'md/cp/art-1/alin-1'"
    )
    conn.execute(
        "insert into provision_version (provision_id, valid_from, text, amended_by, content_hash)"
        " values ('md/cp/art-1/alin-1', '2012-02-03', 'x', 'lege-2012-1', 'h')"
    )
    with pytest.raises(NewerVersions, match="--base-only"):
        import_snapshot(conn, RawStore(tmp_path), "cp", FILE, replay=True)
