"""The static export: public data as JSON files laid out like the API, for when the PC or tunnel is down.

`{out}/bills.json` mirrors GET /bills (all items, no paging), `{out}/bills/{id}.json` GET /bills/{id},
and so on (docs/contracts.md section 9). The UI swaps the API base URL for the export one and adds `.json`.

Every provision an exported change set targets, or an exported review cites, names or lists as affected is
exported too: `provisions/{id}.json` as GET /provisions/{id} answers on the export day (absent when it is not
in force then), and `provisions/{id}/history.json` as GET /provisions/{id}/history. They are read from the
corpus tables, in the shapes of the `get_provision` and `get_history` tools (contract 5).
The export is written to a temporary folder and swapped in, so a reader never sees half of it.
"""

import json
import shutil
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import psycopg
from pydantic_core import to_jsonable_python

from coliziune.amendments.render import render
from coliziune.api import reads
from coliziune.api.queue import get_review
from coliziune.contracts import HistoryEntry, ProvisionView, parse_version_id, version_id
from coliziune.contracts.change_set import ChangeSet
from coliziune.contracts.ids import PROVISION_ID_RE, VERSION_ID_RE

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
    cited: set[str] = set()
    for change_set_id in change_sets:
        folder = tmp / "change-sets" / change_set_id
        latest = reads.get_change_set(conn, change_set_id, None)
        assert latest is not None
        cited |= targets(latest)
        _write(folder.with_suffix(".json"), latest.model_dump(mode="json"))
        _write(folder / "render.json", {"id": latest.id, "revision": latest.revision, "text": render(latest)})
        summaries = reads.change_set_reviews(conn, change_set_id)
        _write(folder / "reviews.json", summaries)
        for summary in summaries:
            row = get_review(conn, summary["review_id"])
            if row is not None and row.status == "done":
                _write(tmp / "reviews" / f"{row.id}.json", reads.review_json(row))
                reviews += 1
                if row.result is not None:
                    cited |= provisions_of(row.result.model_dump(mode="json"))
    provisions = export_provisions(conn, tmp / "provisions", cited, date.today())
    stats = {
        "bills": len(bills),
        "proposals": len(proposals),
        "change_sets": len(change_sets),
        "reviews": reviews,
        "provisions": provisions,
    }
    _write(tmp / "index.json", {"exported_at": datetime.now(UTC), **stats})

    old = out.with_name(out.name + ".old")
    shutil.rmtree(old, ignore_errors=True)
    if out.exists():
        out.rename(old)
    tmp.rename(out)
    shutil.rmtree(old, ignore_errors=True)
    return stats


def targets(change_set: ChangeSet) -> set[str]:
    """The provisions a change set's operations target."""
    return {str(op.target) for op in change_set.ops}


def provisions_of(result: dict[str, Any]) -> set[str]:
    """The provisions a review result names: finding targets, cited versions and affected provisions."""
    found: set[str] = set(result.get("affected") or [])
    for finding in result.get("findings") or []:
        found.add(finding["target"])
        found |= {
            str(parse_version_id(v)[0]) for v in finding.get("citations") or [] if VERSION_ID_RE.fullmatch(v)
        }
    return {p for p in found if PROVISION_ID_RE.fullmatch(p)}


_HEADING = """
with recursive up(id, parent_id, heading, depth) as (
  select id, parent_id, heading, 0 from provision where id = %(id)s
  union all
  select p.id, p.parent_id, p.heading, up.depth + 1 from provision p join up on p.id = up.parent_id
)
select heading from up where heading is not null order by depth limit 1
"""


def export_provisions(conn: psycopg.Connection, folder: Path, ids: set[str], today: date) -> int:
    """Write `{id}.json` (in force on `today`) and `{id}/history.json` for each id the corpus has."""
    written = 0
    for provision_id in sorted(ids):
        row = conn.execute("select act_id from provision where id = %s", (provision_id,)).fetchone()
        if row is None:
            continue  # e.g. the target of an insert: the corpus does not have it yet
        act = row[0]
        versions = conn.execute(
            "select valid_from, valid_to, amended_by, text from provision_version"
            " where provision_id = %s order by valid_from",
            (provision_id,),
        ).fetchall()
        history = [
            HistoryEntry(
                version=version_id(provision_id, valid_from),
                valid_from=valid_from,
                valid_to=valid_to,
                amended_by=amended_by,
                text=text,
            )
            for valid_from, valid_to, amended_by, text in versions
        ]
        _write(folder / provision_id / "history.json", [h.model_dump(mode="json") for h in history])
        current = next(
            (h for h in history if h.valid_from <= today and (h.valid_to is None or h.valid_to > today)), None
        )
        if current is not None:
            heading = conn.execute(_HEADING, {"id": provision_id}).fetchone()
            children = conn.execute(
                "select p.id from provision p where p.parent_id = %s and exists (select 1"
                " from provision_version v where v.provision_id = p.id and v.valid_from <= %s"
                " and (v.valid_to is null or v.valid_to > %s) and v.text <> '') order by p.ordinal",
                (provision_id, today, today),
            ).fetchall()
            view = ProvisionView(
                id=provision_id,
                version=current.version,
                act=act,
                heading=heading[0] if heading else None,
                text=current.text,
                valid_from=current.valid_from,
                valid_to=current.valid_to,
                amended_by=current.amended_by,
                children=[c[0] for c in children],
            )
            _write(folder / f"{provision_id}.json", view.model_dump(mode="json"))
        written += 1
    return written
