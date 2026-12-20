"""Normalisation, joining wrapped lines, and taking an act out of an issue without page furniture."""

import pytest

from coliziune.corpus.segment import act_lines, body_size, clean, is_furniture
from coliziune.corpus.text import join_wrapped, normalise
from coliziune.extract import Line


def test_normalise_uses_comma_below_and_single_spaces() -> None:
    assert normalise("  Prescripţia   şi  ŞTAMPILA  Ţara ") == "Prescripția și ȘTAMPILA Țara"
    assert normalise("pînă și până") == "pînă și până"  # î and â are kept as printed


def test_join_wrapped_rejoins_hyphenated_words() -> None:
    assert join_wrapped(["infracți-", "unile săvîrșite"]) == "infracțiunile săvîrșite"
    assert join_wrapped(["în scopul de a-", "l face"]) == "în scopul de a-l face"  # a clitic keeps the hyphen
    assert join_wrapped(["Republicii Moldova -", "Ministerul"]) == "Republicii Moldova - Ministerul"
    assert join_wrapped(["prima linie", "", "a doua"]) == "prima linie a doua"


def line(text: str, *, bold: bool = False, size: float = 8.5, page: int = 1, column: int = 1) -> Line:
    return Line(page, column, 0.0, text, bold, size)


def test_furniture_is_dropped() -> None:
    body = 8.5
    for text in ("Nr. 72-74 (3405-3407) 14 aprilie 2009", "14 aprilie 2009 Nr. 72-74", "(3405-3407)", "60"):
        assert is_furniture(line(text), body), text
    assert is_furniture(line("Republicat în temeiul articolului III", size=6.0), body)
    assert is_furniture(line("PREŞEDINTELE PARLAMENTULUI", bold=True), body)
    assert is_furniture(line("Nr. 985-XV. Chişinău, 18 aprilie 2002.", bold=True), body)
    assert is_furniture(line("Eugenia OSTAPCIUC", bold=True), body)
    assert not is_furniture(line("(1) Prezentul cod este unica lege penală."), body)
    assert not is_furniture(line("Articolul 1. Legea penală", bold=True), body)


def test_running_header_of_the_issues_since_2021_is_dropped() -> None:
    """Issues since 2021 carry `6 monitorul.gov.md` / `monitorul.gov.md 5` and `PARTEA I` on each page."""
    body = 8.5
    for text in (
        "6 monitorul.gov.md",
        "monitorul.gov.md 13",
        "monitorul.gov.md",
        "PARTEA I",
        "PARTEA a II-a",
    ):
        assert is_furniture(line(text), body), text
    assert not is_furniture(line("PARTEA GENERALĂ", bold=True), body)
    assert not is_furniture(line("vezi monitorul.gov.md pentru detalii"), body)


def test_act_lines_run_from_the_title_to_the_next_issuer_heading() -> None:
    lines = [
        line("Legi, hotărîri ale Parlamentului", bold=True),
        line("195 CODUL PENAL", bold=True),
        line("Articolul 1. Legea penală", bold=True),
        line("(1) Text."),
        line("Acte ale Curţii de Conturi a Republicii Moldova", bold=True),
        line("6 HOTĂRÎRE", bold=True),
    ]
    assert [ln.text for ln in act_lines(lines, "195 CODUL PENAL")] == [
        "195 CODUL PENAL",
        "Articolul 1. Legea penală",
        "(1) Text.",
    ]
    with pytest.raises(ValueError, match="not found"):
        act_lines(lines, "196 CODUL SUBSOLULUI")


def test_clean_keeps_text_lines_and_measures_the_body_size() -> None:
    lines = [line("(1) Un text destul de lung pentru corp."), line("6", size=12.0), line("Notă", size=6.0)]
    assert body_size(lines) == 8.5
    assert [ln.text for ln in clean(lines)] == ["(1) Un text destul de lung pentru corp."]
