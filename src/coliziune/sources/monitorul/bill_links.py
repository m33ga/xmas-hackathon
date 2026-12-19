"""Adopted bills linked to the laws they became (docs/architecture.md, review flows, step 8).

The Parliament portal gives a published bill its law number (`AdoptionNumber`) and the gazette issue
(`OfficialGazetteNumber`, `Nr. 645-648 din 15.12.2026`). When that issue is stored, its contents list the
law with the same number; the bill is then linked to that act (`lege-2026-287`) in `bill_act`. A bill whose
issue is not stored yet is linked by a later sync.
"""

import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from typing import Any

import psycopg

from coliziune.contracts import numbered_act_id

_GAZETTE_RE = re.compile(
    r"Nr\.?\s*([\d]+(?:\s*-\s*\d+)?)\s+din\s+(\d{1,2})\.(\d{1,2})\.(\d{4})", re.IGNORECASE
)


@dataclass(frozen=True, slots=True)
class GazetteRef:
    number: str
    published_on: date


def gazette_ref(value: str | None) -> GazetteRef | None:
    """`Nr. 645-648 din 15.12.2026` -> issue number `645-648` of 15 December 2026."""
    match = _GAZETTE_RE.search(value or "")
    if match is None:
        return None
    number = re.sub(r"\s+", "", match.group(1))
    return GazetteRef(number, date(int(match.group(4)), int(match.group(3)), int(match.group(2))))


def law_entry(contents: list[dict[str, Any]], adoption_number: str) -> dict[str, Any] | None:
    """The law numbered `adoption_number` in an issue's contents."""
    wanted = re.match(r"\d+", adoption_number or "")
    if wanted is None:
        return None
    for entry in contents:
        number = re.match(r"\d+", entry.get("act_number") or "")
        if (
            number
            and number.group() == wanted.group()
            and (entry.get("title") or "").lower().startswith("lege")
        ):
            return entry
    return None


@dataclass
class LinkStats:
    published: int = 0
    linked: int = 0
    already: int = 0
    issue_not_stored: int = 0
    no_reference: list[str] = field(default_factory=list)
    not_in_contents: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def link_bills(conn: psycopg.Connection, now: datetime | None = None) -> LinkStats:
    """Link every published bill whose gazette issue is stored and not linked yet."""
    now = now or datetime.now(UTC)
    stats = LinkStats()
    rows = conn.execute(
        "select b.id, b.details from bill b where b.details ? 'OfficialGazetteNumber'"
        " and coalesce(b.details->>'OfficialGazetteNumber', '') <> ''"
    ).fetchall()
    linked = {row[0] for row in conn.execute("select bill_id from bill_act").fetchall()}
    for bill_id, details in rows:
        stats.published += 1
        if bill_id in linked:
            stats.already += 1
            continue
        ref = gazette_ref(details.get("OfficialGazetteNumber"))
        if ref is None or not details.get("AdoptionNumber"):
            stats.no_reference.append(f"{bill_id}: {details.get('OfficialGazetteNumber')!r}")
            continue
        issue = conn.execute(
            "select id, number, contents from gazette_issue where number = %s and published_on = %s",
            (ref.number, ref.published_on),
        ).fetchone()
        if issue is None:
            stats.issue_not_stored += 1
            continue
        issue_id, number, contents = issue
        entry = law_entry(contents, details["AdoptionNumber"])
        if entry is None:
            stats.not_in_contents.append(f"{bill_id}: law {details['AdoptionNumber']} not in MO{number}")
            continue
        year = date.fromisoformat(entry["act_date"]).year if entry.get("act_date") else ref.published_on.year
        act_id = numbered_act_id("lege", year, int(re.match(r"\d+", entry["act_number"]).group()))
        conn.execute(
            "insert into bill_act (bill_id, act_id, issue_id, entry, gazette_ref, linked_at)"
            " values (%s, %s, %s, %s, %s, %s) on conflict (bill_id) do nothing",
            (
                bill_id,
                act_id,
                issue_id,
                entry["number"],
                f"MO{number}/{ref.published_on.strftime('%d.%m.%Y')} art.{entry['number']}",
                now,
            ),
        )
        stats.linked += 1
    return stats
