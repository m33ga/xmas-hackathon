"""Finding amending laws in issues: candidates, pages, and the lines of one law."""

import json
from datetime import date

import pytest

from coliziune.corpus.laws import LawEntry, act_lines, is_candidate, law_text, page_range, title_pages
from coliziune.extract import Line


def test_candidates_are_part_one_laws_that_amend_or_name_the_code() -> None:
    assert is_candidate({"part": 1, "title": "Lege privind modificarea și completarea unor acte legislative"})
    assert is_candidate({"part": 1, "title": "Lege pentru abrogarea articolului 5 din Codul penal"})
    assert is_candidate({"part": None, "title": "Lege privind modificarea Codului penal"})
    assert not is_candidate({"part": 1, "title": "Lege pentru aderarea Republicii Moldova la Convenție"})
    assert not is_candidate({"part": 1, "title": "Decret pentru promulgarea Legii privind modificarea"})
    assert not is_candidate({"part": 2, "title": "Lege privind modificarea"})


def test_law_entry_ids() -> None:
    entry = LawEntry(1755, date(2012, 2, 3), "25-28", 77, "Lege ...", "245", date(2011, 12, 2))
    assert entry.act_id == "lege-2011-245"
    assert entry.gazette_ref == "MO25-28/03.02.2012 art.77"
    assert (
        LawEntry(1, date(2009, 4, 1), "1", 5, "Lege", "277-XVI", date(2008, 12, 18)).act_id == "lege-2008-277"
    )
    with pytest.raises(ValueError):
        _ = LawEntry(1, date(2009, 4, 1), "1", 5, "Lege", None, None).act_id


PAGES = [
    "Nr. 25-28\nPARTEA I\n76\nD E C R E T\npentru promulgarea",  # page 1: a decree
    "text\n77\nmai mult text\nL E G E\nprivind modificarea",  # page 2: law 77, number and title apart
    "continuarea legii 77\n78\n",  # page 3: a page number equal to an entry, no spaced word
    "79 L E G E\npentru modificarea",  # page 4: the next law, number and title on one line
]


def test_title_pages_and_range() -> None:
    assert title_pages(PAGES, 77) == [1]
    assert title_pages(PAGES, 79) == [3]
    assert title_pages(PAGES, 78) == []
    assert page_range(PAGES, 1, 77, [76, 77, 78, 79]) == [2, 3, 4]
    assert page_range(PAGES, 3, 79, [76, 77, 79]) == [4]


def bold(text: str, size: float = 12.0) -> Line:
    return Line(1, 0, 0.0, text, True, size)


def body(text: str) -> Line:
    return Line(1, 1, 0.0, text, False, 8.5)


def test_act_lines_and_text() -> None:
    lines = [
        bold("76 D E C R E T"),
        body("Se promulgă Legea nr. 245."),
        bold("77 L E G E"),
        bold("privind modificarea", 10.0),
        body("Art. I. \u2013 Codul penal ... se modifică după cum urmează: articolul 123 va avea urmă-"),
        body("torul cuprins:"),
        body("14 aprilie 2009 Nr. 72-74"),
        bold("PREŞEDINTELE PARLAMENTULUI", 8.0),
        bold("79 L E G E"),
        body("Art. 1. \u2013 Altă lege."),
    ]
    law = act_lines(lines, 77)
    assert law[0].text == "77 L E G E" and law[-1].text.startswith("PREŞEDINTELE")
    assert law_text(law).splitlines() == [
        "77 L E G E",
        "privind modificarea",
        "Art. I. \u2013 Codul penal ... se modifică după cum urmează: articolul 123 va avea următorul"
        " cuprins:",
    ]
    assert act_lines(lines, 80) == []


def test_codes_named_in_any_spacing_or_spelling() -> None:
    from coliziune.corpus.laws import codes_named

    assert codes_named("Codul penal al Republicii Moldova nr. 985-XV") == ["cp"]
    assert codes_named("articolul 5 din Codului de procedură\npenală") == ["cpp"]
    assert codes_named("Codul contravenţional și Codul  fiscal") == ["cc", "cf"]
    assert codes_named("Legea nr. 100/2017 cu privire la actele normative") == []


def test_title_found_when_pdfium_joins_the_letters() -> None:
    page = "Nr. 353. Chişinău, 22 decembrie 2022.\nLEGE\npentru modificarea unor acte normative\n4\n"
    assert title_pages([page], 4) == [0]
    assert title_pages(["4 HOTĂRÎRE\ncu privire la"], 4) == [0]
    assert title_pages(["4\nLEGEA nr. 100 se modifică"], 4) == []


def _blank_pdf() -> bytes:
    import io

    import pypdfium2 as pdfium

    document = pdfium.PdfDocument.new()
    document.new_page(595, 842)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


@pytest.mark.integration
def test_a_law_not_found_is_recorded_once_and_skipped_after(tmp_path) -> None:
    from coliziune.corpus.laws import extract_laws
    from coliziune.db import apply_migrations, connect
    from coliziune.sources.raw import RawStore

    (tmp_path / "x.pdf").write_bytes(_blank_pdf())
    reads: list[str] = []

    class CountingStore(RawStore):
        def read(self, relative: str) -> bytes:
            reads.append(relative)
            return super().read(relative)

    store = CountingStore(tmp_path)
    day = date(2099, 3, 6)
    contents = [
        {
            "part": 1,
            "issuer": "Parlamentul",
            "number": 7,
            "title": "Lege pentru modificarea Codului penal",
            "act_number": "12",
            "act_date": "2099-02-20",
        }
    ]
    with connect() as conn:
        apply_migrations(conn)
        conn.commit()
        conn.execute("select 1")  # outer transaction: everything below is rolled back
        conn.execute(
            "insert into source_document (sha256, source, url, retrieved_at, media_type, path)"
            " values ('test-blank', 'test', 'test://blank', now(), 'application/pdf', 'x.pdf')"
            " on conflict (sha256) do nothing"
        )
        conn.execute(
            "insert into gazette_issue (id, number, published_on, parts, contents, list_hash, source_sha256,"
            " checked_at) values (9099001, '1-2', %s, '{1}', %s::jsonb, 'h', 'test-blank', now())",
            (day, json.dumps(contents)),
        )
        first = extract_laws(conn, store, day, day)
        assert len(first.not_found) == 1 and "title not found" in first.not_found[0]
        problem = conn.execute(
            "select problem from gazette_act where issue_id = 9099001 and entry = 7"
        ).fetchone()[0]
        assert problem == "title not found in the issue's page text"

        second = extract_laws(conn, store, day, day)
        assert second.already == 1 and second.not_found == []
        assert reads == ["x.pdf"]  # the second run did not open the PDF again
        conn.rollback()
