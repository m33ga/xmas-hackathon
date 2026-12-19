"""Column-aware extraction: reading order on synthetic pages, superscripts, and the 2009 Criminal Code."""

import re

import pytest

from coliziune.extract import FULL, LEFT, RIGHT, find_gutter, pdf_text, reading_order
from coliziune.extract.pdf import mark_superscripts
from coliziune.sources.raw import raw_root

WIDTH = 595.0
CODE_2009 = "166117b2c60b45bdc06b123432e58f52f19bd5a766a1186748b5e08a423b692a"


def word(text: str, x0: float, top: float, width: float | None = None) -> dict:
    return {"text": text, "x0": x0, "x1": x0 + (width or 6 * len(text)), "top": top, "bottom": top + 9}


def column_row(left: str, right: str, top: float) -> list[dict]:
    return [word(left, 40, top, 240), word(right, 310, top, 240)]


def two_column_page() -> list[dict]:
    words = [word("195 CODUL PENAL", 230, 50, 140)]  # a centred title across the gutter
    for n in range(1, 11):
        words += column_row(f"left {n}", f"right {n}", 60 + 12 * n)
    return words


def test_two_columns_are_read_left_then_right_after_a_full_width_title() -> None:
    order = reading_order(two_column_page(), WIDTH)
    assert order[0] == (FULL, 50, "195 CODUL PENAL")
    assert [text for column, _, text in order if column == LEFT] == [f"left {n}" for n in range(1, 11)]
    texts = [text for _, _, text in order]
    assert texts.index("left 10") < texts.index("right 1")
    assert {column for column, _, _ in order} == {FULL, LEFT, RIGHT}


def test_a_full_width_row_between_column_blocks_keeps_its_place() -> None:
    words = [*column_row("a1", "b1", 60), *column_row("a2", "b2", 72)]
    words += [word("PARTEA SPECIALĂ", 230, 90, 140)]
    words += [*column_row("a3", "b3", 110), *column_row("a4", "b4", 122)]
    words += [w for n in range(5, 12) for w in column_row(f"a{n}", f"b{n}", 122 + 12 * n)]
    texts = [text for _, _, text in reading_order(words, WIDTH)]
    assert texts[:5] == ["a1", "a2", "b1", "b2", "PARTEA SPECIALĂ"]
    assert texts.index("a11") < texts.index("b3")


def test_one_column_page_is_read_row_by_row() -> None:
    words = [word(f"row {n} continues across the middle of the page", 40, 60 + 12 * n, 500) for n in range(8)]
    assert find_gutter(words, WIDTH) is None
    order = reading_order(words, WIDTH)
    assert [column for column, _, _ in order] == [FULL] * 8
    assert order[0][2].startswith("row 0")


def test_words_on_one_row_are_ordered_by_x() -> None:
    words = [word("second", 120, 60), word("first", 40, 61)]
    assert reading_order(words, WIDTH) == [(FULL, 61, "first second")]


def char(text: str, x0: float, size: float = 8.5, top: float = 100.0) -> dict:
    return {"text": text, "x0": x0, "x1": x0 + size * 0.5, "top": top, "size": size}


def test_small_digits_after_a_number_become_superscripts() -> None:
    chars = [char("1", 10), char("3", 14.25), char("4", 18.5), char("1", 22.75, size=4.9)]
    assert "".join(c["text"] for c in mark_superscripts(chars, 8.5)) == "134¹"
    chars += [char("0", 25.2, size=4.9)]  # a second small digit: 134¹⁰
    assert "".join(c["text"] for c in mark_superscripts(chars, 8.5)) == "134¹⁰"


def test_body_size_digits_and_distant_small_digits_stay() -> None:
    chars = [char("(", 10), char("1", 14.25), char(")", 18.5), char("2", 40, size=4.9)]
    assert "".join(c["text"] for c in mark_superscripts(chars, 8.5)) == "(1)2"


@pytest.fixture(scope="module")
def code_2009():
    path = raw_root() / CODE_2009[:2] / f"{CODE_2009}.pdf"
    if not path.exists():
        pytest.skip(f"{path} not present: run `coliziune gazette sync --since 2009-04-14 --until 2009-04-14`")
    return pdf_text(path.read_bytes())


def test_2009_criminal_code_reads_in_order(code_2009) -> None:
    texts = [line.text for line in code_2009.lines]
    start = texts.index("Articolul 16. Clasificarea infracţiunilor")
    assert texts[start + 1].startswith("(1) În funcţie de caracterul şi gradul prejudiciabil")
    headings = [t for t in texts if re.match(r"^Articolul \d+[¹²³⁴⁵⁶⁷⁸⁹⁰]*\. ", t)]
    assert len(headings) > 400
    assert any(t.startswith("Articolul 134¹. Substanţe narcotice") for t in texts)
    assert not [t for t in texts if re.search(r"\S\s+Articolul \d+\.", t)], (
        "a heading inside a line: columns mixed"
    )
    assert code_2009.empty_pages == (2,)
