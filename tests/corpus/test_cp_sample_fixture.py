"""Checks on tests/fixtures/corpus/cp-sample.sql, the WS1 fixture other workstreams build against."""

import hashlib
import re
from pathlib import Path

import pytest

from coliziune.contracts.ids import ProvisionId
from coliziune.db import apply_migrations, connect

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "corpus" / "cp-sample.sql"
SQL = FIXTURE.read_text(encoding="utf-8")

ARTICLES = {"md/cp/art-16", "md/cp/art-60", "md/cp/art-95", "md/cp/art-97", "md/cp/art-326"}

# ('id', 'cp', parent or null, ordinal, heading or null)
PROVISION_ROW = re.compile(r"\('(md/cp/[^']+)', 'cp', (null|'[^']+'), (\d+), (?:null|'(?:[^']|'')*')\)")
# ('id', 'valid_from', null, 'text', null, 'hash')
VERSION_ROW = re.compile(
    r"\('(md/cp/[^']+)', '(\d{4}-\d{2}-\d{2})', null, '((?:[^']|'')*)', null, '([0-9a-f]{64})'\)"
)


def provisions() -> list[tuple[str, str | None, int]]:
    return [
        (pid, None if parent == "null" else parent.strip("'"), int(ordinal))
        for pid, parent, ordinal in PROVISION_ROW.findall(SQL)
    ]


def versions() -> dict[str, tuple[str, str, str]]:
    return {
        pid: (valid_from, text.replace("''", "'"), digest)
        for pid, valid_from, text, digest in VERSION_ROW.findall(SQL)
    }


def test_every_provision_id_is_canonical_and_its_parent_matches():
    rows = provisions()
    assert len(rows) == 43
    for pid, parent, _ordinal in rows:
        parsed = ProvisionId.parse(pid)
        assert str(parsed) == pid
        assert (str(parsed.parent) if parsed.parent else None) == parent


def test_articles_and_units_cover_the_sample():
    ids = {pid for pid, _p, _o in provisions()}
    assert {pid for pid in ids if pid.count("/") == 2} == ARTICLES
    assert {f"md/cp/art-16/alin-{n}" for n in range(1, 7)} <= ids
    assert {f"md/cp/art-60/alin-1/lit-{x}" for x in "abcde"} <= ids
    # As printed in 2009: art. 95 alin. (3) and art. 326 alin. (2) lit. a) had already been repealed.
    assert "md/cp/art-95/alin-3" not in ids
    assert "md/cp/art-326/alin-2/lit-a" not in ids


def test_each_provision_has_one_version_with_a_correct_hash():
    rows, vers = provisions(), versions()
    assert set(vers) == {pid for pid, _p, _o in rows}
    for pid, (valid_from, text, digest) in vers.items():
        assert valid_from == "2009-04-14"
        assert text, f"{pid} has empty text (empty means repealed)"
        assert hashlib.sha256(text.encode("utf-8")).hexdigest() == digest, pid


def test_text_is_normalised():
    for pid, (_vf, text, _h) in versions().items():
        assert not set(text) & set("şţŞŢ"), f"{pid} keeps cedilla letters"
        assert "  " not in text, pid
        assert "14 aprilie 2009" not in text and "(3405-3407)" not in text, f"{pid} keeps a page header"
    art16 = versions()["md/cp/art-16/alin-4"][1]
    assert art16.startswith("(4) Infracțiuni grave") and "12 ani" in art16


def test_references_point_inside_the_sample():
    ids = {pid for pid, _p, _o in provisions()}
    refs = re.findall(r"\('(md/cp/[^']+)', '2009-04-14', '(md/cp/[^']+)', '([^']+)'\)", SQL)
    assert len(refs) == 10
    assert ("md/cp/art-95/alin-4", "md/cp/art-60", "art.60 și 97") in refs
    for src, dst, _citation in refs:
        assert src in ids and dst in ids


@pytest.mark.integration
def test_fixture_loads_into_a_migrated_database():
    body = "\n".join(line for line in SQL.splitlines() if line.strip().lower() not in ("begin;", "commit;"))
    with connect() as conn:
        apply_migrations(conn)
        conn.commit()
        try:
            # A database that already holds the real Criminal Code (corpus rebuild) is emptied first;
            # everything is rolled back at the end.
            ids = "select id from provision where act_id = 'cp'"
            conn.execute(f"delete from chunk where provision_id in ({ids})")
            conn.execute(f"delete from reference where from_provision in ({ids}) or to_provision in ({ids})")
            conn.execute(f"delete from provision_version where provision_id in ({ids})")
            conn.execute("delete from provision where act_id = 'cp'")
            conn.execute("delete from act where id = 'cp'")
            conn.execute(body)
            count = lambda table: conn.execute(f"select count(*) from {table}").fetchone()[0]  # noqa: E731
            assert count("provision") >= 43
            assert count("provision_version") >= 43
            assert count("reference") >= 10
            cited = conn.execute(
                "select from_provision from reference where to_provision = %s order by 1", ("md/cp/art-60",)
            ).fetchall()
            assert [row[0] for row in cited] == ["md/cp/art-95/alin-4"]
        finally:
            conn.rollback()
