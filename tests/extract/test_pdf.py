"""Column-aware extraction: reading order on synthetic pages, superscripts, and the 2009 Criminal Code."""

import re

import pytest

from coliziune.extract import FULL, LEFT, RIGHT, find_gutter, pdf_text, reading_order
from coliziune.extract.pdf import mark_superscripts
from coliziune.sources.raw import raw_root

WIDTH = 595.0
CODE_2009 = "166117b2c60b45bdc06b123432e58f52f19bd5a766a1186748b5e08a423b692a"


def word(
    text: str, x0: float, top: float, width: float | None = None, bold: bool = False, size: float = 8.5
) -> dict:
    return {
        "text": text,
        "x0": x0,
        "x1": x0 + (width or 6 * len(text)),
        "top": top,
        "bottom": top + 9,
        "bold": bold,
        "size": size,
    }


def column_row(left: str, right: str, top: float) -> list[dict]:
    return [word(left, 40, top, 240), word(right, 310, top, 240)]


def two_column_page() -> list[dict]:
    words = [word("195 CODUL PENAL", 230, 50, 140, bold=True)]  # a centred title across the gutter
    for n in range(1, 11):
        words += column_row(f"left {n}", f"right {n}", 60 + 12 * n)
    return words


def test_a_page_with_several_acts_keeps_its_columns() -> None:
    """Several large titles across the gutter (one per act) do not turn the page into one column."""
    words: list[dict] = []
    top = 40
    for act in ("201", "202", "203"):
        for n in range(4):  # a four-line caption in 10 pt, each line across the gutter
            words.append(word(f"{act} caption line {n}", 150, top, 300, bold=True, size=10.0))
            top += 12
        for n in range(3):
            words += column_row(f"{act} left {n}", f"{act} right {n}", top)
            top += 12
    order = [line.text for line in reading_order(words, WIDTH)]
    assert order.index("202 left 2") < order.index("202 right 0") < order.index("203 caption line 0")
    assert "201 left 0 201 right 0" not in order


def test_a_large_title_on_one_side_of_the_gutter_starts_a_new_block() -> None:
    """`202 L E G E` sits in the left column while the right column still holds the previous act."""
    words = []
    for n in range(8):
        words += column_row(f"decree left {n}", f"decree right {n}", 40 + 12 * n)
    words.append(word("202 L E G E", 120, 140, 120, bold=True, size=12.0))
    for n in range(8):
        words += column_row(f"law left {n}", f"law right {n}", 160 + 12 * n)
    order = [line.text for line in reading_order(words, WIDTH)]
    assert order.index("decree right 7") < order.index("202 L E G E") < order.index("law left 0")


def test_two_columns_are_read_left_then_right_after_a_full_width_title() -> None:
    order = reading_order(two_column_page(), WIDTH, page=6)
    assert (order[0].page, order[0].column, order[0].top, order[0].text) == (6, FULL, 50, "195 CODUL PENAL")
    assert order[0].bold and not order[1].bold
    assert [line.text for line in order if line.column == LEFT] == [f"left {n}" for n in range(1, 11)]
    texts = [line.text for line in order]
    assert texts.index("left 10") < texts.index("right 1")
    assert {line.column for line in order} == {FULL, LEFT, RIGHT}


def test_a_full_width_row_between_column_blocks_keeps_its_place() -> None:
    words = [*column_row("a1", "b1", 60), *column_row("a2", "b2", 72)]
    words += [word("PARTEA SPECIALĂ", 230, 90, 140)]
    words += [*column_row("a3", "b3", 110), *column_row("a4", "b4", 122)]
    words += [w for n in range(5, 12) for w in column_row(f"a{n}", f"b{n}", 122 + 12 * n)]
    texts = [line.text for line in reading_order(words, WIDTH)]
    assert texts[:5] == ["a1", "a2", "b1", "b2", "PARTEA SPECIALĂ"]
    assert texts.index("a11") < texts.index("b3")


def test_one_column_page_is_read_row_by_row() -> None:
    words = [word(f"row {n} continues across the middle of the page", 40, 60 + 12 * n, 500) for n in range(8)]
    assert find_gutter(words, WIDTH) is None
    order = reading_order(words, WIDTH)
    assert [line.column for line in order] == [FULL] * 8
    assert order[0].text.startswith("row 0")


def test_words_on_one_row_are_ordered_by_x() -> None:
    words = [word("second", 120, 60), word("first", 40, 61)]
    (line,) = reading_order(words, WIDTH)
    assert (line.column, line.top, line.text, line.bold) == (FULL, 61, "first second", False)


def test_a_line_is_bold_when_most_of_it_is_bold() -> None:
    words = [word("Articolul", 40, 60, bold=True), word("22.", 100, 60, bold=True), word("x", 130, 60)]
    assert reading_order(words, WIDTH)[0].bold
    words = [word("a", 40, 60, bold=True), word("long regular phrase", 60, 60)]
    assert not reading_order(words, WIDTH)[0].bold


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
    assert code_2009.lines[start].bold and not code_2009.lines[start + 1].bold
    note = next(line for line in code_2009.lines if "Republicat în temeiul" in line.text)
    assert note.size < code_2009.lines[start + 1].size  # the republication footnote is in small type
    assert texts[start + 1].startswith("(1) În funcţie de caracterul şi gradul prejudiciabil")
    headings = [t for t in texts if re.match(r"^Articolul \d+[¹²³⁴⁵⁶⁷⁸⁹⁰]*\. ", t)]
    assert len(headings) > 400
    assert any(t.startswith("Articolul 134¹. Substanţe narcotice") for t in texts)
    assert not [t for t in texts if re.search(r"\S\s+Articolul \d+\.", t)], (
        "a heading inside a line: columns mixed"
    )
    assert code_2009.empty_pages == (2,)
