"""Parsing a code into provisions, on lines as the extractor gives them."""

from coliziune.corpus.parse import follows, parse_code
from coliziune.extract import Line


def bold(text: str) -> Line:
    return Line(1, 1, 0.0, text, True, 8.5)


def body(text: str) -> Line:
    return Line(1, 1, 0.0, text, False, 8.5)


def parse(*lines: Line):
    return parse_code(lines, "cp")


def test_article_with_wrapped_caption_alineate_letters_and_a_wrapped_sanction() -> None:
    parsed = parse(
        bold("Articolul 326. Traficul"),
        bold("de influenţă"),
        body("(1) Primirea de bani,"),
        body("se pedepsesc cu amendă sau cu închisoare de pînă"),
        body("la 3 ani."),
        body("(2) Aceleaşi acţiuni, săvîrşite:"),
        body("b) de două sau mai multe persoane;"),
        body("c) cu primirea de bunuri în proporţii"),
        body("mari,"),
        body("se pedepsesc cu închisoare de la 2"),
        body("la 6 ani."),
    )
    assert parsed.problems == []
    by_id = parsed.by_id()
    assert list(by_id) == [
        "md/cp/art-326",
        "md/cp/art-326/alin-1",
        "md/cp/art-326/alin-2",
        "md/cp/art-326/alin-2/lit-b",
        "md/cp/art-326/alin-2/lit-c",
    ]
    article = by_id["md/cp/art-326"]
    assert (article.ordinal, article.heading) == (326, "Traficul de influență")
    assert article.text.splitlines()[0] == "Articolul 326. Traficul de influență"
    assert by_id["md/cp/art-326/alin-1"].text == (
        "(1) Primirea de bani,\nse pedepsesc cu amendă sau cu închisoare de pînă la 3 ani."
    )
    assert by_id["md/cp/art-326/alin-2/lit-c"].text == "c) cu primirea de bunuri în proporții mari,"
    alin2 = by_id["md/cp/art-326/alin-2"]
    assert alin2.text.splitlines()[-1] == "se pedepsesc cu închisoare de la 2 la 6 ani."
    assert alin2.own_text == "(2) Aceleași acțiuni, săvîrșite:\nse pedepsesc cu închisoare de la 2 la 6 ani."
    assert [by_id[i].ordinal for i in ("md/cp/art-326/alin-2/lit-b", "md/cp/art-326/alin-2/lit-c")] == [1, 2]


def test_structural_headings_close_an_article_and_are_not_provisions() -> None:
    parsed = parse(
        bold("Articolul 60. Prescripţia"),
        body("Text al articolului 60."),
        bold("Capitolul VII"),
        bold("PEDEAPSA PENALĂ"),
        body("o notă fără articol"),
        bold("Articolul 61. Noţiunea pedepsei"),
        body("(1) Pedeapsa penală este o măsură."),
    )
    by_id = parsed.by_id()
    assert list(by_id) == ["md/cp/art-60", "md/cp/art-61", "md/cp/art-61/alin-1"]
    assert by_id["md/cp/art-60"].text == "Articolul 60. Prescripția\nText al articolului 60."
    assert by_id["md/cp/art-60"].own_text == "Text al articolului 60."


def test_a_marker_after_a_reference_word_or_out_of_sequence_is_a_continuation() -> None:
    parsed = parse(
        bold("Articolul 97. Prescripţia"),
        body("(1) Text, potrivit alin."),
        body("(2) din prezentul articol, continuă."),
        body("(2) Al doilea alineat, cu trimitere la"),
        body("(7) a cincea linie care nu e alineat."),
        body("(4) Al patrulea, alineatul (3) lipsind."),
    )
    ids = list(parsed.by_id())
    assert ids == ["md/cp/art-97", "md/cp/art-97/alin-1", "md/cp/art-97/alin-2", "md/cp/art-97/alin-4"]
    assert (
        parsed.by_id()["md/cp/art-97/alin-1"].text
        == "(1) Text, potrivit alin. (2) din prezentul articol, continuă."
    )


def test_superscripts_points_and_duplicates() -> None:
    parsed = parse(
        bold("Articolul 134¹. Substanţe"),
        body("(1) Prin substanţă se înţelege:"),
        body("1) prima noţiune;"),
        body("2) a doua noţiune, cu:"),
        body("a) o literă;"),
        body("(1¹) Un alineat introdus."),
        bold("Articolul 134¹. Din nou"),
        body("Text."),
    )
    ids = list(parsed.by_id())
    assert ids[:6] == [
        "md/cp/art-134-1",
        "md/cp/art-134-1/alin-1",
        "md/cp/art-134-1/alin-1/pct-1",
        "md/cp/art-134-1/alin-1/pct-2",
        "md/cp/art-134-1/alin-1/pct-2/lit-a",
        "md/cp/art-134-1/alin-1-1",
    ]
    assert parsed.problems == ["art. 134¹: md/cp/art-134-1 appears twice"]


def test_a_marker_printed_without_a_space_gets_one() -> None:
    parsed = parse(bold("Articolul 284. Crearea"), body("(1)Crearea sau conducerea unui grup criminal"))
    assert parsed.by_id()["md/cp/art-284/alin-1"].text == "(1) Crearea sau conducerea unui grup criminal"


def test_follows() -> None:
    assert follows("alin", None, "1")
    assert not follows("alin", None, "1¹")
    assert follows("alin", "1", "1¹") and follows("alin", "1¹", "2") and follows("alin", "2", "4")
    assert not follows("alin", "2", "2") and not follows("alin", "2", "9")
    assert follows("lit", None, "b") and follows("lit", "a", "a¹") and not follows("lit", "c", "b")
