"""Bill sync: when details are fetched again, and a full run against Postgres with a fake portal."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from coliziune.bills.change_sets import latest_change_set
from coliziune.bills.sync import (
    Known,
    base_date,
    content_hash,
    needs_details,
    rebuild_change_sets,
    sync_bills,
)
from coliziune.db import apply_migrations, connect, record_run
from coliziune.sources.parlament import Download, PortalError
from coliziune.sources.raw import RawStore

NOW = datetime(2026, 12, 19, 3, 0, tzinfo=UTC)
DAY = timedelta(days=1)
PDF = (Path(__file__).parent / "files" / "bill-363-2026-editabil.pdf").read_bytes()


def _known(list_hash: str = "h", status: str = "În examinare", checked: datetime | None = NOW) -> Known:
    return Known(list_hash=list_hash, content_hash="c", status=status, checked_at=checked)


@pytest.mark.parametrize(
    ("known", "status", "now", "full", "expected"),
    [
        (None, "În examinare", NOW, False, True),  # new bill
        (_known(list_hash="old"), "Publicat", NOW, False, True),  # list entry changed
        (_known(), "În examinare", NOW + timedelta(hours=1), False, False),  # checked an hour ago
        (_known(), "În examinare", NOW + DAY, False, True),  # in progress, due again
        (_known(status="Publicat"), "Publicat", NOW + 30 * DAY, False, False),  # final status
        (_known(), "Publicat", NOW, True, True),  # --full
    ],
)
def test_needs_details(known: Known | None, status: str, now: datetime, full: bool, expected: bool) -> None:
    assert needs_details(known, "h", status, now, DAY, full) is expected


def test_content_hash_ignores_key_order() -> None:
    assert content_hash({"a": 1, "b": [1, 2]}) == content_hash({"b": [1, 2], "a": 1})


class FakePortal:
    """Two bills: one with an editable text and an opinion, one with only a Russian translation."""

    def __init__(self) -> None:
        self.bill_a, self.bill_b = str(uuid.uuid4()), str(uuid.uuid4())
        self.doc_text, self.doc_opinion, self.doc_ru = (str(uuid.uuid4()) for _ in range(3))
        self.status = "În examinare"
        self.extra_documents: list[dict[str, Any]] = []
        self.calls: list[str] = []
        self.fail_details_for: str | None = None

    def iter_materials(self) -> list[dict[str, Any]]:
        self.calls.append("list")
        return [self._item(self.bill_a, 363, self.status), self._item(self.bill_b, 362, "Publicat")]

    def _item(self, bill_id: str, number: int, status: str) -> dict[str, Any]:
        return {
            "Id": bill_id,
            "Title": f"Proiectul de lege nr. {number}",
            "TypeTitle": "Proiect de lege organică",
            "RegistrationNumber": number,
            "RegistrationDate": "/Date(1790802000000)/",
            "StatusGroupTitle": status,
            "ResponsibleCommittee": "Comisia juridică, pentru numiri și imunități",
            "Authors": [{"FirstName": "Ion", "LastName": "POPESCU"}],
        }

    def material_details(self, material_id: str) -> dict[str, Any]:
        self.calls.append(f"details {material_id}")
        if material_id == self.fail_details_for:
            raise PortalError("HTTP 503 after 4 attempts")
        if material_id == self.bill_a:
            documents = [
                {"Id": self.doc_opinion, "Title": "Aviz DGJ - Avizul juridic", "Url": "https://x/1.pdf"},
                {
                    "Id": self.doc_text,
                    "Title": "Textul proiectului de act normativ (format editabil)",
                    "Url": "https://x/2.docx",
                },
                *self.extra_documents,
            ]
            return {
                "Title": "Proiectul de lege nr. 363",
                "StatusGroupTitle": self.status,
                "Documents": documents,
            }
        return {
            "Title": "Proiectul de lege nr. 362",
            "Documents": [
                {"Id": self.doc_ru, "Title": "Перевод основного текста", "Url": "https://x/3.docx"}
            ],
        }

    def download(self, document_id: str, url: str) -> Download:
        self.calls.append(f"download {document_id}")
        return Download(PDF, "application/pdf", f"https://www.parlament.md/preview?id={document_id}")


@pytest.fixture
def conn() -> Iterator[Any]:
    with connect(autocommit=True) as conn:
        apply_migrations(conn)
        yield conn


@pytest.fixture
def portal(conn: Any) -> Iterator[FakePortal]:
    portal = FakePortal()
    yield portal
    ids = [portal.bill_a, portal.bill_b]
    conn.execute("delete from change_set where bill_id = any(%s::uuid[])", (ids,))
    conn.execute("delete from bill_document where bill_id = any(%s::uuid[])", (ids,))
    conn.execute("delete from bill where id = any(%s::uuid[])", (ids,))


@pytest.mark.integration
def test_sync_stores_bills_documents_and_text(conn: Any, portal: FakePortal, tmp_path: Path) -> None:
    store = RawStore(tmp_path)
    stats = sync_bills(conn, portal, store, now=NOW)

    assert (stats.listed, stats.new, stats.changed, stats.failed) == (2, 2, 0, [])
    assert stats.documents_added == 3
    assert stats.texts_extracted == 1
    assert stats.texts_missing == [f"{portal.bill_b}: no text document"]
    assert portal.calls.count(f"download {portal.doc_text}") == 1

    bill = conn.execute(
        "select registration_number, registered_on::text, status, authors from bill where id = %s",
        (portal.bill_a,),
    ).fetchone()
    assert bill == (363, "2026-10-01", "În examinare", [{"FirstName": "Ion", "LastName": "POPESCU"}])
    docs = dict(
        conn.execute(
            "select kind, text is not null from bill_document where bill_id = %s", (portal.bill_a,)
        ).fetchall()
    )
    assert docs == {"opinion": False, "editable": True}
    text = conn.execute("select text from bill_document where id = %s", (portal.doc_text,)).fetchone()[0]
    assert "articolul 190¹" in text
    (path,) = conn.execute(
        "select s.path from bill_document d"
        " join source_document s on s.sha256 = d.source_sha256 where d.id = %s",
        (portal.doc_text,),
    ).fetchone()
    assert (tmp_path / path).read_bytes() == PDF


@pytest.mark.integration
def test_second_run_changes_nothing(conn: Any, portal: FakePortal, tmp_path: Path) -> None:
    store = RawStore(tmp_path)
    sync_bills(conn, portal, store, now=NOW)
    before = conn.execute(
        "select id, content_hash, updated_at from bill where id in (%s, %s) order by id",
        (portal.bill_a, portal.bill_b),
    ).fetchall()
    portal.calls.clear()

    stats = sync_bills(conn, portal, store, now=NOW + timedelta(hours=1))

    assert (stats.new, stats.changed, stats.skipped, stats.documents_added) == (0, 0, 2, 0)
    assert portal.calls == ["list"]
    after = conn.execute(
        "select id, content_hash, updated_at from bill where id in (%s, %s) order by id",
        (portal.bill_a, portal.bill_b),
    ).fetchall()
    assert after == before


@pytest.mark.integration
def test_bill_in_progress_is_checked_again_and_new_documents_found(
    conn: Any, portal: FakePortal, tmp_path: Path
) -> None:
    store = RawStore(tmp_path)
    sync_bills(conn, portal, store, now=NOW)
    portal.calls.clear()

    unchanged = sync_bills(conn, portal, store, now=NOW + timedelta(days=1))
    assert (unchanged.unchanged, unchanged.changed) == (1, 0)
    assert portal.calls == ["list", f"details {portal.bill_a}"]  # the published bill is not fetched again

    new_doc = str(uuid.uuid4())
    portal.extra_documents = [
        {"Id": new_doc, "Title": "Proiect de act normativ final", "Url": "https://x/4.pdf"}
    ]
    changed = sync_bills(conn, portal, store, now=NOW + timedelta(days=2))
    assert (changed.changed, changed.documents_added, changed.texts_extracted) == (1, 1, 1)
    assert f"download {new_doc}" in portal.calls


@pytest.mark.integration
def test_one_failing_bill_does_not_stop_the_others(conn: Any, portal: FakePortal, tmp_path: Path) -> None:
    portal.fail_details_for = portal.bill_a
    stats = sync_bills(conn, portal, RawStore(tmp_path), now=NOW)
    assert stats.new == 1
    assert len(stats.failed) == 1 and stats.failed[0].startswith(portal.bill_a)
    assert conn.execute("select count(*) from bill where id = %s", (portal.bill_a,)).fetchone()[0] == 0


@pytest.mark.integration
def test_pipeline_run_is_recorded(conn: Any) -> None:
    with record_run(conn, "test-job") as run:
        run.stats = {"listed": 2}
    row = conn.execute(
        "select job, finished_at is not null, stats, error from pipeline_run where id = %s", (run.id,)
    ).fetchone()
    assert row == ("test-job", True, {"listed": 2}, None)

    with pytest.raises(RuntimeError), record_run(conn, "test-job") as failing:
        raise RuntimeError("portal down")
    error = conn.execute("select error from pipeline_run where id = %s", (failing.id,)).fetchone()[0]
    assert error == "RuntimeError: portal down"
    conn.execute("delete from pipeline_run where job = 'test-job'")


def test_base_date_is_the_day_in_chisinau() -> None:
    assert base_date(datetime(2026, 12, 18, 22, 30, tzinfo=UTC)).isoformat() == "2026-12-19"


CP_SAMPLE = {
    "md/cp/art-190": (None, 190, "Articolul 190. Escrocheria"),
    "md/cp/art-284": (None, 284, "Articolul 284. Crearea sau conducerea unei organizații criminale"),
    "md/cp/art-284/alin-2": ("md/cp/art-284", 2, "(2) Aceleași acțiuni ..."),
    "md/cp/art-284/alin-3": (
        "md/cp/art-284",
        3,
        "(3) Aderarea și participarea la o organizație criminală ...",
    ),
}


def _load_cp_versions(conn: Any) -> None:
    for pid, (_, _, text) in CP_SAMPLE.items():
        conn.execute(
            "insert into provision_version (provision_id, valid_from, text, content_hash)"
            " values (%s, '2009-04-14', %s, %s)",
            (pid, text, content_hash(text)),
        )


@pytest.fixture
def cp_sample(conn: Any) -> Iterator[None]:
    """A few Criminal Code provisions in force since 2009, enough for bill 363."""
    if conn.execute("select exists (select 1 from provision where act_id = 'cp')").fetchone()[0]:
        pytest.skip("this database already holds a Criminal Code")
    conn.execute(
        "insert into act (id, kind, title) values ('cp', 'code', 'Codul penal') on conflict do nothing"
    )
    for pid, (parent, ordinal, _) in CP_SAMPLE.items():
        conn.execute(
            "insert into provision (id, act_id, parent_id, ordinal) values (%s, 'cp', %s, %s)",
            (pid, parent, ordinal),
        )
    _load_cp_versions(conn)
    yield
    conn.execute("delete from provision_version where provision_id = any(%s)", (list(CP_SAMPLE),))
    conn.execute("delete from provision where act_id = 'cp' and parent_id is not null")
    conn.execute("delete from provision where act_id = 'cp'")
    conn.execute("delete from act where id = 'cp'")


@pytest.mark.integration
def test_sync_builds_change_sets(conn: Any, portal: FakePortal, tmp_path: Path) -> None:
    stats = sync_bills(conn, portal, RawStore(tmp_path), now=NOW)

    assert (stats.change_sets_saved, stats.change_sets_reviewable) == (1, 0)
    change_set = latest_change_set(conn, "bill-363-2026")
    assert change_set is not None
    assert (change_set.revision, change_set.status, change_set.base_date.isoformat()) == (
        1,
        "not_reviewable",
        "2026-12-19",
    )
    assert str(change_set.origin.bill_id) == portal.bill_a
    assert {u.reason for u in change_set.unparsed} == {"act not consolidated: cp"}
    assert (
        conn.execute("select count(*) from change_set where bill_id = %s", (portal.bill_b,)).fetchone()[0]
        == 0
    )


@pytest.mark.integration
def test_rebuild_after_the_corpus_grows(
    conn: Any, portal: FakePortal, tmp_path: Path, cp_sample: None
) -> None:
    conn.execute("delete from provision_version where provision_id like 'md/cp/%%'")  # corpus not there yet
    sync_bills(conn, portal, RawStore(tmp_path), now=NOW)
    assert latest_change_set(conn, "bill-363-2026").status == "not_reviewable"

    _load_cp_versions(conn)
    rebuilt = rebuild_change_sets(conn, now=NOW + DAY)

    assert (rebuilt.change_sets_saved, rebuilt.change_sets_reviewable, rebuilt.failed) == (1, 1, [])
    change_set = latest_change_set(conn, "bill-363-2026")
    assert (change_set.revision, change_set.status, change_set.base_date.isoformat()) == (
        2,
        "reviewable",
        "2026-12-20",
    )
    assert [op.target for op in change_set.ops] == [
        "md/cp/art-190-1",
        "md/cp/art-284/alin-2-1",
        "md/cp/art-284/alin-3",
        "md/cp/art-284/alin-4",
    ]
    again = rebuild_change_sets(conn, now=NOW + 2 * DAY)
    assert (again.change_sets_saved, again.change_sets_unchanged) == (0, 1)


@pytest.mark.integration
def test_bill_without_amendments_gets_no_change_set(conn: Any, portal: FakePortal, tmp_path: Path) -> None:
    sync_bills(conn, portal, RawStore(tmp_path), now=NOW)
    conn.execute("delete from change_set where bill_id = %s", (portal.bill_a,))
    conn.execute(
        "update bill_document set text = %s where id = %s",
        (
            "HOTĂRÂRE privind numirea în funcție a unui membru al Comisiei Electorale Centrale",
            portal.doc_text,
        ),
    )
    stats = rebuild_change_sets(conn, now=NOW)
    assert (stats.not_amending, stats.change_sets_saved) == (1, 0)
    assert latest_change_set(conn, "bill-363-2026") is None
