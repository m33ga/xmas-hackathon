"""Parsers for monitorul.gov.md, on pages copied from the site (tests/sources/files/monitorul)."""

from datetime import date
from pathlib import Path

from coliziune.sources.monitorul import PdfLocation, parse_contents, parse_search, parse_viewer

FILES = Path(__file__).parent / "files" / "monitorul"


def _read(name: str) -> str:
    return (FILES / name).read_text(encoding="utf-8")


def test_search_page_lists_issues_in_page_order() -> None:
    issues = parse_search(_read("search-page.html"))
    assert [issue.id for issue in issues] == [3064, 1510]
    recent, old = issues
    assert (recent.number, recent.published_on) == ("173-174", date(2025, 4, 5))
    assert (old.number, old.published_on) == ("72-74", date(2009, 4, 14))
    assert old.access == "Acces limitat"


def test_parts_with_their_own_pdf() -> None:
    recent, old = parse_search(_read("search-page.html"))
    assert recent.parts == (1, 2, 3)
    assert old.parts == ()


def test_contents_keep_part_issuer_and_act_reference() -> None:
    recent, old = parse_search(_read("search-page.html"))
    code = next(entry for entry in old.contents if entry.number == 195)
    assert code.part == 1
    assert (
        code.issuer
        == "Legi, hotărîri ale Parlamentului Republicii Moldova, decrete ale Președintelui Republicii Moldova"
    )
    assert code.title.startswith("Codul penal al Republicii Moldova")
    assert (code.act_number, code.act_date) == ("985-XV", date(2002, 4, 18))
    assert {entry.part for entry in old.contents} == {1, 2, 3}

    law = next(entry for entry in recent.contents if entry.number == 202)
    assert law.part == 1
    assert law.title.startswith("Lege pentru interpretarea articolului 7 din Legea nr. 243/2021")
    assert (law.act_number, law.act_date) == ("69", date(2025, 4, 4))


def test_issuer_heading_split_by_a_line_break_is_joined() -> None:
    block = (
        "<p><strong>Acte ale ministerelor<br />Acte ale Comisiei</strong></p>"
        "<p>310. Hotărîre (nr. 17/6, 3 aprilie 2009)</p>"
    )
    (entry,) = parse_contents(block)
    assert entry.issuer == "Acte ale ministerelor / Acte ale Comisiei"


def test_contents_entry_without_act_reference() -> None:
    block = "<p><strong>Acte ale Guvernului</strong></p><p>328. Dispoziție fără număr</p>"
    (entry,) = parse_contents(block)
    assert (entry.part, entry.issuer, entry.number) == (None, "Acte ale Guvernului", 328)
    assert (entry.act_number, entry.act_date) == (None, None)


def test_empty_search_page() -> None:
    assert parse_search(_read("search-empty.html")) == []


def test_viewer_gives_file_and_upload_folder() -> None:
    assert parse_viewer(_read("viewer-1510.html")) == PdfLocation("EuXcH0wla6fKjR6hyYy0.pdf", "December2021")
    assert parse_viewer("<html><body>Documentul nu este disponibil</body></html>") is None
