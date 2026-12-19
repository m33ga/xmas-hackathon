import json

import pytest

from coliziune.ops.export import export
from tests.api.test_app import BILL_CS, BILL_ID, conn  # noqa: F401  (fixture)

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
