"""Gazette sync: month windows, listing hash, and a full run against Postgres with a fake gazette."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from coliziune.db import apply_migrations, connect
from coliziune.sources.monitorul import Download, GazetteError, ListedIssue, PdfLocation, parse_search
from coliziune.sources.monitorul.sync import listing_hash, month_windows, sync_gazette
from coliziune.sources.raw import RawStore

FILES = Path(__file__).parent / "files" / "monitorul"
NOW = datetime(2026, 12, 19, 3, 0, tzinfo=UTC)


def test_month_windows_cover_the_range_newest_first() -> None:
    windows = list(month_windows(date(2025, 2, 20), date(2025, 4, 5)))
    assert windows == [
        (date(2025, 4, 1), date(2025, 4, 5)),
        (date(2025, 3, 1), date(2025, 3, 31)),
        (date(2025, 2, 20), date(2025, 2, 28)),
    ]
    assert list(month_windows(date(2024, 12, 31), date(2025, 1, 1))) == [
        (date(2025, 1, 1), date(2025, 1, 1)),
        (date(2024, 12, 31), date(2024, 12, 31)),
    ]
    assert list(month_windows(date(2025, 2, 1), date(2025, 1, 1))) == []


def test_listing_hash_changes_with_the_contents_only() -> None:
    issue = parse_search((FILES / "search-page.html").read_text(encoding="utf-8"))[0]
    assert listing_hash(issue) == listing_hash(replace(issue))
    assert issue.contents
    assert listing_hash(issue) != listing_hash(replace(issue, contents=issue.contents[:1]))


class FakeGazette:
    """Issue 3064 split in parts, issue 1510 in one file, and one issue whose viewer shows no document."""

    def __init__(self) -> None:
        self.issues = parse_search((FILES / "search-page.html").read_text(encoding="utf-8"))
        self.issues.append(ListedIssue(9999, "1-2", date(2025, 4, 1), None, (), ()))
        self.calls: list[str] = []
        self.fail_for: int | None = None

    def iter_issues(self, start: date, end: date) -> Iterator[ListedIssue]:
        self.calls.append(f"list {start}..{end}")
        yield from (issue for issue in self.issues if start <= issue.published_on <= end)

    def locate_pdf(self, issue_id: int, part: int | None = None) -> PdfLocation | None:
        self.calls.append(f"locate {issue_id} part {part}")
        if issue_id == self.fail_for:
            raise GazetteError("HTTP 404")
        return None if issue_id == 9999 else PdfLocation(f"{issue_id}.pdf", "April2025")

    def download(self, location: PdfLocation) -> Download:
        self.calls.append(f"download {location.document}")
        return Download(
            b"%PDF-1.5 " + location.document.encode(), "application/pdf", f"https://x/{location.document}"
        )


@pytest.fixture
def conn():
    # One transaction, rolled back at the end: the per-issue transactions of the sync become savepoints,
    # and issues a developer has really fetched (1510, 3064) are left as they were.
    with connect() as connection:
        apply_migrations(connection)
        connection.commit()
        for table in ("bill_act", "gazette_act"):
            connection.execute(f"delete from {table} where issue_id in (1510, 3064, 9999)")
        connection.execute("delete from gazette_issue where id in (1510, 3064, 9999)")
        yield connection
        connection.rollback()


@pytest.mark.integration
def test_sync_stores_issues_and_pdfs_once(conn, tmp_path: Path) -> None:
    gazette, store = FakeGazette(), RawStore(tmp_path)
    stats = sync_gazette(conn, gazette, store, since=date(2009, 4, 1), until=date(2025, 4, 30), now=NOW)
    assert (stats.listed, stats.new, stats.pdfs_stored, stats.failed) == (3, 3, 2, [])
    assert stats.no_document == ["9999 (Nr. 1-2, 2025-04-01)"]
    assert "locate 3064 part 1" in gazette.calls
    assert "locate 1510 part None" in gazette.calls

    rows = conn.execute(
        "select g.id, g.document, g.parts, d.source, d.media_type from gazette_issue g"
        " left join source_document d on d.sha256 = g.source_sha256"
        " where g.id in (1510, 3064, 9999) order by g.id"
    ).fetchall()
    assert rows == [
        (1510, "issue", [], "monitorul", "application/pdf"),
        (3064, "part-1", [1, 2, 3], "monitorul", "application/pdf"),
        (9999, None, [], None, None),
    ]
    contents = conn.execute("select contents from gazette_issue where id = 1510").fetchone()[0]
    code = next(entry for entry in contents if entry["number"] == 195)
    assert (code["part"], code["act_number"], code["act_date"]) == (1, "985-XV", "2002-04-18")

    gazette.calls.clear()
    again = sync_gazette(conn, gazette, store, since=date(2009, 4, 1), until=date(2025, 4, 30), now=NOW)
    assert (again.new, again.changed, again.unchanged, again.pdfs_stored) == (0, 0, 3, 0)
    assert not [call for call in gazette.calls if call.startswith("download")]


@pytest.mark.integration
def test_one_failing_issue_does_not_stop_the_others(conn, tmp_path: Path) -> None:
    gazette = FakeGazette()
    gazette.fail_for = 3064
    stats = sync_gazette(
        conn, gazette, RawStore(tmp_path), since=date(2009, 4, 1), until=date(2025, 4, 30), now=NOW
    )
    assert stats.failed == ["3064: GazetteError: HTTP 404"]
    assert stats.pdfs_stored == 1
    stored = conn.execute("select id from gazette_issue where id in (1510, 3064) order by id").fetchall()
    assert stored == [(1510,)]  # 3064 rolled back with its own transaction


@pytest.mark.integration
def test_limit_stops_the_listing(conn, tmp_path: Path) -> None:
    stats = sync_gazette(
        conn,
        FakeGazette(),
        RawStore(tmp_path),
        since=date(2009, 4, 1),
        until=date(2025, 4, 30),
        now=NOW,
        limit=1,
    )
    assert stats.listed == 1


class FlakyGazette(FakeGazette):
    """The search fails for one month (a network error), works for the others."""

    def iter_issues(self, start: date, end: date) -> Iterator[ListedIssue]:
        if (start.year, start.month) == (2025, 4):
            raise GazetteError("GET /ro/search: ConnectError after 4 attempts")
        yield from super().iter_issues(start, end)


@pytest.mark.integration
def test_a_failed_month_is_reported_and_the_others_still_run(conn, tmp_path: Path) -> None:
    stats = sync_gazette(
        conn, FlakyGazette(), RawStore(tmp_path), since=date(2009, 4, 1), until=date(2025, 4, 30), now=NOW
    )
    assert stats.failed == ["listing 2025-04-01..2025-04-30: GET /ro/search: ConnectError after 4 attempts"]
    assert stats.pdfs_stored == 1  # issue 1510 of 2009 still came in


def test_has_law_looks_at_part_one_laws_only() -> None:
    from coliziune.sources.monitorul.pages import ContentsEntry
    from coliziune.sources.monitorul.sync import has_law

    def issue(*entries: ContentsEntry) -> ListedIssue:
        return ListedIssue(
            id=1, number="1-2", published_on=date(2015, 1, 9), access="free", parts=(1,), contents=entries
        )

    law = ContentsEntry(1, "Parlamentul", 4, "Lege pentru modificarea Codului penal", "12", None)
    decision = ContentsEntry(1, "Guvernul", 5, "Hotărîre cu privire la ...", "7", None)
    notice = ContentsEntry(4, None, 6, "Lege ... (anunț)", None, None)
    assert has_law(issue(law, decision))
    assert not has_law(issue(decision, notice))
    assert not has_law(issue())
