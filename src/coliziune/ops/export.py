"""The static export: public data as JSON files laid out like the API, for when the PC or tunnel is down.

`{out}/bills.json` mirrors GET /bills (all items, no paging), `{out}/bills/{id}.json` GET /bills/{id},
and so on (docs/contracts.md section 9). The UI swaps the API base URL for the export one and adds `.json`.
The export is written to a temporary folder and swapped in, so a reader never sees half of it.
"""

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from pydantic_core import to_jsonable_python

from coliziune.amendments.render import render
from coliziune.api import reads
from coliziune.api.queue import get_review

DEFAULT_OUT = Path("data/export")


def _all(fetch: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    page = 1
    while batch := fetch(page)["items"]:
        items += batch
        page += 1
    return items


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(to_jsonable_python(value), ensure_ascii=False, indent=1), encoding="utf-8")


def export(conn: psycopg.Connection, out: Path = DEFAULT_OUT) -> dict[str, int]:
    tmp = out.with_name(out.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    bills = _all(lambda page: reads.list_bills(conn, None, page))
    proposals = _all(lambda page: reads.list_proposals(conn, None, page))
    _write(tmp / "bills.json", {"total": len(bills), "items": bills})
    _write(tmp / "proposals.json", {"total": len(proposals), "items": proposals})
    for bill in bills:
        _write(tmp / "bills" / f"{bill['id']}.json", reads.get_bill(conn, bill["id"]))

    change_sets = [b["change_set"]["id"] for b in bills if b["change_set"]] + [p["id"] for p in proposals]
    reviews = 0
    for change_set_id in change_sets:
        folder = tmp / "change-sets" / change_set_id
        latest = reads.get_change_set(conn, change_set_id, None)
        assert latest is not None
        _write(folder.with_suffix(".json"), latest.model_dump(mode="json"))
        _write(folder / "render.json", {"id": latest.id, "revision": latest.revision, "text": render(latest)})
        summaries = reads.change_set_reviews(conn, change_set_id)
        _write(folder / "reviews.json", summaries)
        for summary in summaries:
            row = get_review(conn, summary["review_id"])
            if row is not None and row.status == "done":
                _write(tmp / "reviews" / f"{row.id}.json", reads.review_json(row))
                reviews += 1
    stats = {
        "bills": len(bills),
        "proposals": len(proposals),
        "change_sets": len(change_sets),
        "reviews": reviews,
    }
    _write(tmp / "index.json", {"exported_at": datetime.now(UTC), **stats})

    old = out.with_name(out.name + ".old")
    shutil.rmtree(old, ignore_errors=True)
    if out.exists():
        out.rename(old)
    tmp.rename(out)
    shutil.rmtree(old, ignore_errors=True)
    return stats
