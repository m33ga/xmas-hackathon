import json
from datetime import date

import pytest

from coliziune.ops.export import export, export_provisions, provisions_of
from tests.api.test_app import ACT, BILL_CS, BILL_ID, CHANGED, TARGET, conn  # noqa: F401  (fixture)

pytestmark = pytest.mark.integration


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_export_mirrors_the_api_layout(conn, tmp_path):  # noqa: F811
    out = tmp_path / "export"
    (out).mkdir()
    (out / "stale.json").write_text("{}", encoding="utf-8")
    stats = export(conn, out)
    assert stats["bills"] >= 1 and stats["reviews"] >= 1
    assert not (out / "stale.json").exists()  # replaced as a whole
    assert any(b["id"] == str(BILL_ID) for b in read(out / "bills.json")["items"])
    assert read(out / "bills" / f"{BILL_ID}.json")["change_set"]["id"] == BILL_CS
    assert read(out / "change-sets" / f"{BILL_CS}.json")["revision"] == 1
    assert "Articolul" in read(out / "change-sets" / BILL_CS / "render.json")["text"]
    [summary] = read(out / "change-sets" / BILL_CS / "reviews.json")
    assert read(out / "reviews" / f"{summary['review_id']}.json")["result"]["risk_score"] == 14
    assert read(out / "index.json")["bills"] == stats["bills"]


def test_export_writes_provisions_with_their_history(conn, tmp_path):  # noqa: F811
    conn.execute("update provision set heading = 'Obiectul legii' where id = %s", (f"md/{ACT}/art-2",))
    folder = tmp_path / "provisions"
    written = export_provisions(conn, folder, {TARGET, CHANGED, f"md/{ACT}/art-9"}, date(2026, 12, 19))
    assert written == 2  # art. 9 is not in the corpus
    target = read(folder / f"{TARGET}.json")
    assert (target["version"], target["heading"], target["text"]) == (
        f"{TARGET}@2000-01-01",
        "Obiectul legii",
        "(1) Text inițial.",
    )
    changed = read(folder / f"{CHANGED}.json")
    assert (changed["version"], changed["text"]) == (f"{CHANGED}@2000-01-01", "(1) Text vechi.")
    history = read(folder / CHANGED / "history.json")
    assert [h["version"] for h in history] == [f"{CHANGED}@2000-01-01", f"{CHANGED}@2026-12-20"]


def test_the_export_counts_provisions(conn, tmp_path):  # noqa: F811
    stats = export(conn, tmp_path / "export")
    assert read(tmp_path / "export" / "index.json")["provisions"] == stats["provisions"]


def test_provisions_of_a_review_result():
    result = {
        "affected": ["md/cp/art-16"],
        "findings": [
            {"target": "md/cp/art-326/alin-1", "citations": ["md/cp/art-60/alin-1@2009-04-14", "nonsense"]}
        ],
    }
    assert provisions_of(result) == {"md/cp/art-16", "md/cp/art-326/alin-1", "md/cp/art-60/alin-1"}
