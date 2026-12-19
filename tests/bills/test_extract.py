"""Text extraction on the real "format editabil" PDF of bill 363/2026."""

from pathlib import Path

import pytest

from coliziune.bills.extract import NoText, document_text, normalise, pdf_text
from coliziune.contracts import ParseResult

PDF = (Path(__file__).parent / "files" / "bill-363-2026-editabil.pdf").read_bytes()


def test_superscripts_are_restored() -> None:
    text = pdf_text(PDF)
    assert "se introduce articolul 190¹ cu" in text
    assert "Articolul 190¹. Sustragerea bunurilor prin comunicații electronice" in text
    assert "se introduce alin.(2¹) care va avea următorul conținut:" in text
    assert "articolul 1901" not in text
    assert "alin.(21)" not in text


def test_small_print_that_is_not_a_superscript_is_left_alone() -> None:
    assert "MD-2004" in pdf_text(PDF)  # letterhead in a smaller font


def test_page_numbers_and_cedillas_are_gone() -> None:
    lines = pdf_text(PDF).splitlines()
    assert not [line for line in lines if line.isdigit()]
    assert not any(c in "şţ" for line in lines for c in line)


def test_extracted_text_parses() -> None:
    from coliziune.amendments import ParseContext, parse

    text = pdf_text(PDF)
    law = text[text.index("Art. I.") : text.index("PREȘEDINTELE")]
    result = parse(law, ParseContext(source_act="proiect-2026-363"))
    assert isinstance(result, ParseResult)
    assert [op.target for op in result.ops] == [
        "md/cp/art-190-1",
        "md/cp/art-284/alin-2-1",
        "md/cp/art-284/alin-3",
        "md/cp/art-284/alin-4",
    ]


def test_not_a_pdf() -> None:
    with pytest.raises(NoText, match="not a PDF"):
        document_text(b"<html>", "text/html")


def test_normalise() -> None:
    assert normalise("Articolul  5 ş ţ\n\n 12 \nsfârşit") == "Articolul 5 ș ț\nsfârșit"
