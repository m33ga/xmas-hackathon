"""Amendment parser on real amending wording (bills 261/2026 and 363/2026 on parlament.md).

The expected operations below were checked by hand against the bill texts in `texts/`. They are the
labelled sample for the parser's automatic share and error rate (see `test_labelled_sample_report`).
"""

import json
from pathlib import Path

import pytest

from coliziune.amendments import ParseContext, parse
from coliziune.contracts import ChangeSet, ParseResult, Position

DATA = Path(__file__).parent / "texts"
FIXTURES = Path(__file__).parents[1] / "fixtures" / "changesets"

BILL_261 = ParseContext(source_act="proiect-2026-261")
CP = ParseContext(source_act="lege-2024-1", act="cp")

BILL_261_ART_I = [
    ("art. I pct. 1", "substitute", "md/cp/art-21/alin-3", None),
    ("art. I pct. 1", "substitute", "md/cp/art-21/alin-4", None),
    ("art. I pct. 1", "insert", "md/cp/art-21/alin-6", "md/cp/art-21/alin-5"),
    ("art. I pct. 2", "substitute", "md/cp/art-34/alin-1", None),
    ("art. I pct. 2", "insert", "md/cp/art-34/alin-6", "md/cp/art-34/alin-5"),
    ("art. I pct. 3", "substitute", "md/cp/art-60/alin-1", None),
    ("art. I pct. 4", "replace", "md/cp/art-63", None),
    ("art. I pct. 5", "replace", "md/cp/art-73/alin-1", None),
    ("art. I pct. 5", "insert", "md/cp/art-73/alin-3", "md/cp/art-73/alin-2"),
    ("art. I pct. 6", "insert", "md/cp/art-73-1", "md/cp/art-73"),
    ("art. I pct. 6", "insert", "md/cp/art-73-2", "md/cp/art-73-1"),
    ("art. I pct. 6", "insert", "md/cp/art-73-3", "md/cp/art-73-2"),
    ("art. I pct. 6", "insert", "md/cp/art-73-4", "md/cp/art-73-3"),
    ("art. I pct. 6", "insert", "md/cp/art-73-5", "md/cp/art-73-4"),
    ("art. I pct. 7", "insert", "md/cp/art-75/alin-4", "md/cp/art-75/alin-3"),
    ("art. I pct. 7", "insert", "md/cp/art-75/alin-5", "md/cp/art-75/alin-4"),
    ("art. I pct. 8", "insert", "md/cp/art-111-1", "md/cp/art-111"),
    ("art. I pct. 9", "append_words", "md/cp/art-112/alin-1/lit-b", None),
    ("art. I pct. 10", "substitute", "md/cp/art-134-21/alin-1", None),
    ("art. I pct. 11", "insert", "md/cp/art-134-28", "md/cp/art-134-27"),
    ("art. I pct. 13", "substitute", "md/cp/art-176-1/alin-2", None),
    ("art. I pct. 14", "insert", "md/cp/art-243/alin-3/lit-a-1", "md/cp/art-243/alin-3/lit-a"),
    ("art. I pct. 15", "append_words", "md/cp/art-284/alin-1", None),
    ("art. I pct. 15", "append_words", "md/cp/art-284/alin-2", None),
    ("art. I pct. 15", "append_words", "md/cp/art-284/alin-3", None),
    ("art. I pct. 16", "append_words", "md/cp/art-333/alin-1", None),
    ("art. I pct. 16", "append_words", "md/cp/art-333/alin-2", None),
    ("art. I pct. 16", "append_words", "md/cp/art-333/alin-3", None),
    ("art. I pct. 16", "append_words", "md/cp/art-333/alin-4", None),
    ("art. I pct. 17", "append_words", "md/cp/art-334/alin-1", None),
    ("art. I pct. 17", "substitute", "md/cp/art-334/alin-2", None),
    ("art. I pct. 17", "substitute", "md/cp/art-334/alin-3", None),
    ("art. I pct. 17", "substitute", "md/cp/art-334/alin-4", None),
    ("art. I pct. 18", "substitute", "md/cp/art-346", None),
    ("art. I pct. 18", "append_words", "md/cp/art-346", None),
]

BILL_261_ART_III_XI = [
    ("art. IV", "insert", "md/lege-2007-121/art-26/alin-1/lit-g-1", "md/lege-2007-121/art-26/alin-1/lit-g"),
    ("art. V pct. 1", "substitute", "md/lege-2007-220/art-19/alin-1/lit-f", None),
    ("art. V pct. 2", "substitute", "md/lege-2007-220/art-33/alin-1/lit-q-2", None),
    ("art. VI", "insert", "md/lege-2008-179/art-8-1/lit-f", "md/lege-2008-179/art-8-1/lit-e"),
    ("art. VII", "insert", "md/lege-2011-160/art-11/alin-1/lit-f", "md/lege-2011-160/art-11/alin-1/lit-e"),
    ("art. VIII", "insert", "md/lege-2014-161/art-27/alin-2-1", "md/lege-2014-161/art-27/alin-2"),
    ("art. IX", "replace", "md/lege-2018-121/art-29/alin-1", None),
    ("art. X", "insert", "md/lege-2025-325/art-58/alin-1-1", "md/lege-2025-325/art-58/alin-1"),
]


BILL_477 = [("art. unic pct. 2", "append_words", "md/lege-2026-9/art-37/alin-8", None)]
BILL_478 = [
    ("art. I pct. 1", "append_words", "md/lege-2025-164/art-118/alin-10", None),
    ("art. I pct. 2", "insert", "md/lege-2025-164/art-118/alin-15", "md/lege-2025-164/art-118/alin-14"),
]
BILL_2026 = ParseContext(source_act="proiect-2026-477")


def _read(name: str) -> str:
    return (DATA / name).read_text(encoding="utf-8")


def _summary(result: ParseResult) -> list[tuple[str, str, str, str | None]]:
    return [
        (op.source.unit if op.source else "", op.op, op.target, op.position.after if op.position else None)
        for op in result.ops
    ]


def test_bill_261_criminal_code_part() -> None:
    result = parse(_read("bill-261-2026-art-I.txt"), BILL_261)
    assert _summary(result) == BILL_261_ART_I
    assert [u.reason for u in result.unparsed] == [
        "heading change: contract 3 has no operation for a heading"
    ]
    assert (
        "dispoziția alineatului (1)" in result.unparsed[0].quote
    )  # the second change of point 12 is kept too


def test_bill_261_other_acts() -> None:
    result = parse(_read("bill-261-2026-art-III-XI.txt"), BILL_261)
    assert _summary(result) == BILL_261_ART_III_XI
    assert len(result.unparsed) == 5
    assert {u.reason for u in result.unparsed} == {"act not in the act codes table: Codul de executare"}
    assert result.unparsed[0].quote.startswith("Articolul 284: se completează cu alineatul (1¹)")


def test_bill_363_matches_its_change_set_fixture() -> None:
    fixture = ChangeSet.model_validate_json((FIXTURES / "bill-363-2026.json").read_text(encoding="utf-8"))
    result = parse(_read("bill-363-2026.txt"), ParseContext(source_act="proiect-2026-363"))
    assert result.unparsed == []
    strip_quote = {"source": {"quote"}}
    assert [op.model_dump(exclude=strip_quote) for op in result.ops] == [
        op.model_dump(exclude=strip_quote) for op in fixture.ops
    ]


def test_every_op_keeps_its_source() -> None:
    result = parse(_read("bill-261-2026-art-I.txt"), BILL_261)
    op = result.ops[0]
    assert op.confidence == "rule"
    assert op.source is not None
    assert op.source.act == "proiect-2026-261"
    assert op.source.quote.startswith("La articolul 21: la alineatul (3) cuvintele „cu excepția")


def test_words_substituted() -> None:
    result = parse(_read("bill-261-2026-art-I.txt"), BILL_261)
    op = next(o for o in result.ops if o.target == "md/cp/art-176-1/alin-2")
    assert op.find == "Negarea sau contestarea în public"
    assert op.text == "Negarea, contestarea, încuviințarea, justificarea sau minimizarea vădită, în public"


def test_words_added_after_words_become_a_substitution() -> None:
    result = parse(_read("bill-261-2026-art-I.txt"), BILL_261)
    op = next(o for o in result.ops if o.target == "md/cp/art-134-21/alin-1")
    assert (op.op, op.find) == ("substitute", "religie sau convingeri religioase")
    assert op.text == "religie sau convingeri religioase, descendență"


def test_sanction_completed_appends_words() -> None:
    result = parse(_read("bill-261-2026-art-I.txt"), BILL_261)
    op = next(o for o in result.ops if o.target == "md/cp/art-284/alin-2")
    assert op.op == "append_words"
    assert op.text == (
        ", iar persoana juridică se pedepsește cu amendă în mărime de la 15000 la 20000 de unități "
        "convenționale, cu lichidarea persoanei juridice"
    )


def test_inserted_articles_are_cut_at_their_headings() -> None:
    result = parse(_read("bill-261-2026-art-I.txt"), BILL_261)
    texts = {o.target: o.text for o in result.ops if o.op == "insert"}
    assert texts["md/cp/art-73-3"].startswith("Articolul 73³. Plasarea sub supraveghere judiciară")
    assert "Articolul 73⁴" not in texts["md/cp/art-73-3"]
    assert texts["md/cp/art-134-28"].splitlines()[0] == "Articolul 134²⁸. Cifra totală de afaceri"


def test_single_replace_with_context_act() -> None:
    text = "La articolul 326, alineatul (1) va avea următorul cuprins:\n„(1) Pretinderea ... până la 5 ani.”"
    result = parse(text, CP)
    assert [(o.op, o.target, o.text) for o in result.ops] == [
        ("replace", "md/cp/art-326/alin-1", "(1) Pretinderea ... până la 5 ani.")
    ]


@pytest.mark.parametrize(
    ("text", "targets"),
    [
        ("La articolul 326, alineatul (3) se abrogă.", ["md/cp/art-326/alin-3"]),
        (
            "La articolul 326, alineatele (2) și (3) se abrogă.",
            ["md/cp/art-326/alin-2", "md/cp/art-326/alin-3"],
        ),
        (
            "La articolul 16 alineatul (3), literele b)-d) se abrogă.",
            [f"md/cp/art-16/alin-3/lit-{x}" for x in "bcd"],
        ),
        ("Articolul 106¹ se abrogă.", ["md/cp/art-106-1"]),
    ],
)
def test_repeal(text: str, targets: list[str]) -> None:
    result = parse(text, CP)
    assert [(o.op, o.target) for o in result.ops] == [("repeal", t) for t in targets]


def test_words_deleted_with_guillemets() -> None:
    result = parse("La articolul 90 din Legea nr. 100/2017, cuvintele «în termen» se exclud.", CP)
    assert [(o.op, o.target, o.find) for o in result.ops] == [
        ("delete_words", "md/lege-2017-100/art-90", "în termen")
    ]


def test_first_unit_cannot_be_placed() -> None:
    result = parse("Articolul 5 se completează cu alineatul (1) cu următorul cuprins:\n„(1) Text.”", CP)
    assert result.ops == []
    assert "first unit" in result.unparsed[0].reason


def test_anchor_inside_named_unit() -> None:
    text = (
        "La articolul 243 alineatul (3), după litera b) se introduce litera a¹) "
        "cu următorul cuprins:\n„a¹) X;”"
    )
    [op] = parse(text, CP).ops
    assert (op.target, op.position) == (
        "md/cp/art-243/alin-3/lit-a-1",
        Position(after="md/cp/art-243/alin-3/lit-b"),
    )


def test_insert_before_a_unit() -> None:
    text = (
        "1. La articolul 5, înainte de alineatul (2) se introduce alineatele (1¹) și (1²) "
        "cu următorul cuprins:\n"
        "„(1¹) X.\n(1²) Y.”.\n2. Înainte de articolul 5 se introduce articolul 4¹ cu următorul cuprins:\n"
        "„Articolul 4¹. Titlu\n(1) Z.”."
    )
    result = parse(text, CP)
    assert [(op.target, op.position) for op in result.ops] == [
        ("md/cp/art-5/alin-1-1", Position(before="md/cp/art-5/alin-2")),
        ("md/cp/art-5/alin-1-2", Position(after="md/cp/art-5/alin-1-1")),
        ("md/cp/art-4-1", Position(before="md/cp/art-5")),
    ]


def test_quoted_words_do_not_trigger_partial_change() -> None:
    result = parse("La articolul 346, cuvintele „fraza a doua” se substituie cu cuvintele „dispoziția”.", CP)
    assert [(op.op, op.find, op.text) for op in result.ops] == [("substitute", "fraza a doua", "dispoziția")]


def test_unclosed_quote_is_not_guessed() -> None:
    result = parse("Articolul 5 va avea următorul cuprins:\n„Articolul 5. Titlu\n(1) Text.", CP)
    assert result.ops == []
    assert "never closed" in result.unparsed[0].reason


def test_unknown_formula_goes_to_unparsed() -> None:
    result = parse("La articolul 5, alineatul (2) se modifică în mod corespunzător.", CP)
    assert result.ops == []
    assert result.unparsed[0].reason == "no known formula"


def test_final_provisions_are_skipped() -> None:
    text = "Art. II. \u2013 Prezenta lege intră în vigoare la data publicării în Monitorul Oficial."
    assert parse(text, CP) == ParseResult()


def test_cedilla_is_normalised() -> None:
    result = parse("La articolul 5, cuvintele „şase” se substituie cu cuvintele „ţară”.", CP)
    assert (result.ops[0].find, result.ops[0].text) == ("șase", "țară")


def test_labelled_sample_report() -> None:
    """Automatic share and error rate on the labelled sample; printed with `pytest -s`."""
    results = [
        (parse(_read("bill-261-2026-art-I.txt"), BILL_261), BILL_261_ART_I),
        (parse(_read("bill-261-2026-art-III-XI.txt"), BILL_261), BILL_261_ART_III_XI),
        (parse(_read("bill-363-2026.txt"), ParseContext(source_act="proiect-2026-363")), None),
        (parse(_read("bill-477-2026.txt"), BILL_2026), BILL_477),
        (parse(_read("bill-478-2026.txt"), BILL_2026), BILL_478),
    ]
    parsed_quotes = {op.source.quote for result, _ in results for op in result.ops if op.source}
    unparsed = sum(len(result.unparsed) for result, _ in results)
    wrong = sum(_summary(result) != labels for result, labels in results if labels is not None)
    report = {
        "instructions": len(parsed_quotes) + unparsed,
        "parsed": len(parsed_quotes),
        "unparsed": unparsed,
        "automatic_share": round(len(parsed_quotes) / (len(parsed_quotes) + unparsed), 3),
        "wrong_ops": wrong,
    }
    print(json.dumps(report))
    assert wrong == 0


def test_articol_unic_opening_scopes_its_points() -> None:
    result = parse(_read("bill-477-2026.txt"), BILL_2026)
    assert _summary(result) == BILL_477
    assert result.ops[0].text.startswith("La alegerea și revocarea membrilor Consiliului")
    assert result.ops[0].text.endswith("pentru ultimul loc disponibil.")


def test_change_to_one_sentence_is_reported_as_partial() -> None:
    result = parse(_read("bill-477-2026.txt"), BILL_2026)
    assert [u.reason for u in result.unparsed] == [
        "change to part of a unit (teză): contract 3 has no operation for it"
    ]
    assert result.unparsed[0].quote.startswith("În prima teză, textul „art. 38 lit. a)\u2013c)”")


def test_draft_with_art_points_wrong_quote_and_missing_marker() -> None:
    result = parse(_read("bill-478-2026.txt"), BILL_2026)
    assert result.unparsed == []
    assert _summary(result) == BILL_478
    appended, inserted = result.ops
    assert appended.text.startswith("Este interzisă deconectarea instalațiilor electrice")
    assert inserted.text.startswith("(15) Furnizorul nu are dreptul să solicite")


def test_new_law_is_not_read_as_amendments() -> None:
    assert parse(_read("bill-475-2026-excerpt.txt"), BILL_2026) == ParseResult()


def test_single_instruction_still_needs_no_article() -> None:
    result = parse("La articolul 326, alineatul (3) se abrogă.", CP)
    assert [(o.op, o.target) for o in result.ops] == [("repeal", "md/cp/art-326/alin-3")]


def test_sentence_appended_without_unit_number_uses_the_scope() -> None:
    text = (
        "Art. I. \u2013 Codul penal al Republicii Moldova nr. 985/2002 se modifică după cum urmează:\n"
        "1. La articolul 60:\n"
        "alineatul (1) se completează cu următoarea frază: „Termenul curge de la data faptei.”"
    )
    result = parse(text, ParseContext(source_act="lege-2024-1"))
    assert [(o.op, o.target, o.text) for o in result.ops] == [
        ("append_words", "md/cp/art-60/alin-1", "Termenul curge de la data faptei.")
    ]


def test_articolul_with_roman_numeral_is_an_article() -> None:
    text = "Articolul I. - Codul penal al Republicii Moldova nr. 985/2002 se modifică după cum urmează:\n"
    text += "1. La articolul 326, alineatul (3) se abrogă."
    result = parse(text, ParseContext(source_act="lege-2024-1"))
    assert [(o.source.unit, o.op, o.target) for o in result.ops] == [
        ("art. I pct. 1", "repeal", "md/cp/art-326/alin-3")
    ]


def test_range_inside_quoted_words_does_not_break_the_bill() -> None:
    """Bill 457/2026 point 16: a typo ("se substitute") and a range ("10)-13¹)") inside the quoted words."""
    text = (
        "Art. I. \u2013 Codul de procedură penală al Republicii Moldova nr. 122/2003"
        " se modifică după cum urmează:\n"
        "1. La articolul 498 alineatul (3), textul „pct. 10)-13)” se substitute cu\n"
        "textul „pct. 10)-13¹)”.\n"
    )
    result = parse(text, ParseContext(source_act="proiect-2026-457"))
    assert result.unparsed == []
    assert [(o.op, o.target, o.find, o.text) for o in result.ops] == [
        ("substitute", "md/cpp/art-498/alin-3", "pct. 10)-13)", "pct. 10)-13¹)")
    ]


def test_point_without_any_formula_is_reported() -> None:
    text = (
        "Art. I. \u2013 Codul penal al Republicii Moldova nr. 985/2002 se modifică după cum urmează:\n"
        "1. La articolul 16 alineatul (3), textul „de până la 5 ani” se schimbă în „de până la 7 ani”.\n"
    )
    result = parse(text, ParseContext(source_act="lege-2024-1"))
    assert result.ops == []
    assert [u.reason for u in result.unparsed] == ["no known formula"]


def test_unexpandable_range_is_unparsed_not_raised() -> None:
    result = parse("La articolul 5, alineatele (10)-(13¹) se abrogă.", CP)
    assert result.ops == []
    assert result.unparsed[0].reason == "cannot expand range 10-13-1"


def test_clauses_under_an_unreadable_heading_are_all_unparsed() -> None:
    text = (
        "Art. I. \u2013 Codul penal al Republicii Moldova nr. 985/2002 se modifică după cum urmează:\n"
        "1. La articolul 5 alineatele (1) și (2):\n"
        "cuvintele „șase” se substituie cu cuvintele „șapte”;\n"
        "cuvintele „opt” se exclud.\n"
    )
    result = parse(text, ParseContext(source_act="lege-2024-1"))
    assert result.ops == []
    assert len(result.unparsed) == 2
    assert all(u.reason.startswith("heading of the point not read: ") for u in result.unparsed)


CP_INTRO = "Art. I. \u2013 Codul penal al Republicii Moldova nr. 985/2002 se modifică după cum urmează:\n"


def test_point_starting_with_any_capitalised_word_is_split() -> None:
    """Bill 104/2026: point 3 starts with "Codul", so main merged points 3 to 7 into point 2."""
    text = (
        CP_INTRO + "1. Articolul 209 va avea următorul cuprins:\n"
        "„Articolul 209. Atragerea minorilor la consumul ilegal de droguri\n"
        "se pedepsesc cu închisoare de la 7 la 10 ani”.\n"
        "2. Codul se completează cu articolul 216¹ cu următorul cuprins:\n"
        "„Articolul 216¹. Încălcarea măsurilor de restricție\n"
        "(1) Text.”\n"
        "3. Articolul 248:\n"
        "alineatul (7) va avea următorul cuprins:\n"
        "„(7) Text nou.”;\n"
        "articolul se completează cu alineatul (8) cu următorul cuprins:\n"
        "„(8) Alt text.”\n"
    )
    result = parse(text, ParseContext(source_act="proiect-2026-104"))
    assert result.unparsed == []
    assert [(o.source.unit, o.op, o.target) for o in result.ops] == [
        ("art. I pct. 1", "replace", "md/cp/art-209"),
        ("art. I pct. 2", "insert", "md/cp/art-216-1"),
        ("art. I pct. 3", "replace", "md/cp/art-248/alin-7"),
        ("art. I pct. 3", "insert", "md/cp/art-248/alin-8"),
    ]


def test_numbered_definitions_inside_quoted_text_are_not_points() -> None:
    """Bill 399/2026: numbered definitions inside a quoted article are part of its text."""
    text = (
        "Art. V. \u2013 Legea nr. 270/2018 privind sistemul unitar de salarizare"
        " se modifică după cum urmează:\n"
        "1. La articolul 1, alineatul (2) se abrogă.\n"
        "2. Articolul 4 va avea următorul cuprins:\n"
        "„Articolul 4. Noțiuni principale\n"
        "1. clasă de salarizare \u2013 nivelul de poziționare a funcției;\n"
        "3. drepturi salariale \u2013 retribuțiile bănești;\n"
        "4. Funcție vacantă \u2013 funcție liberă, fără titular.”\n"
        "3. Legea se completează cu articolul 10¹ cu următorul cuprins:\n"
        "„Articolul 10¹. Limitarea sporului pentru performanță\n"
        "Suma anuală a drepturilor nu poate depăși limita.”\n"
    )
    result = parse(text, ParseContext(source_act="proiect-2026-399"))
    assert result.unparsed == []
    assert [(o.source.unit, o.op, o.target) for o in result.ops] == [
        ("art. V pct. 1", "repeal", "md/lege-2018-270/art-1/alin-2"),
        ("art. V pct. 2", "replace", "md/lege-2018-270/art-4"),
        ("art. V pct. 3", "insert", "md/lege-2018-270/art-10-1"),
    ]
    assert "4. Funcție vacantă" in result.ops[1].text


def test_plural_replace_is_cut_at_each_unit() -> None:
    """Bill 461/2026 point: `literele a) și b) vor avea următorul cuprins: „a) ...” „b) ...”`."""
    text = (
        "La articolul 17: literele a) și b) vor avea următorul cuprins:\n"
        "„a) transportarea militarilor încorporați în serviciul militar în termen;”\n"
        "„b) transportarea la locul de trai a militarilor eliberați din serviciu;”."
    )
    result = parse(text, CP)
    assert [(o.op, o.target, o.text) for o in result.ops] == [
        (
            "replace",
            "md/cp/art-17/lit-a",
            "a) transportarea militarilor încorporați în serviciul militar în termen;",
        ),
        (
            "replace",
            "md/cp/art-17/lit-b",
            "b) transportarea la locul de trai a militarilor eliberați din serviciu;",
        ),
    ]


def test_plural_replace_of_articles() -> None:
    text = (
        "Articolele 218 și 219 vor avea următorul cuprins:\n"
        "„Articolul 218. Prescrierea ilegală a medicamentelor\n(1) Text unu.\n"
        "Articolul 219. Organizarea ori întreținerea speluncilor\n(1) Text doi.”"
    )
    result = parse(text, CP)
    assert [(o.op, o.target) for o in result.ops] == [
        ("replace", "md/cp/art-218"),
        ("replace", "md/cp/art-219"),
    ]
    assert result.ops[1].text.startswith("Articolul 219. Organizarea")


def test_words_introduced_after_words() -> None:
    """Bill 235/2026: `după cuvântul „Salariul” se introduce cuvântul „mediu”`."""
    result = parse(
        "La articolul 6 alineatul (2), după cuvântul „Salariul” se introduce cuvântul „mediu”;", CP
    )
    assert [(o.op, o.target, o.find, o.text) for o in result.ops] == [
        ("substitute", "md/cp/art-6/alin-2", "Salariul", "Salariul mediu")
    ]


@pytest.mark.parametrize(
    ("text", "find"),
    [
        (
            "La articolul 3 litera c), cuvintele ,,și a amestecurilor” se exclud;",
            "și a amestecurilor",
        ),  # bill 297
        (
            "La articolul 3 litera c), cuvintele ”și a amestecurilor” se exclud;",
            "și a amestecurilor",
        ),  # bill 315
    ],
)
def test_odd_opening_quotes_are_read(text: str, find: str) -> None:
    result = parse(text, CP)
    assert [(o.op, o.target, o.find) for o in result.ops] == [("delete_words", "md/cp/art-3/lit-c", find)]


def test_law_named_with_its_title_before_the_number() -> None:
    """Bill 251/2026 Art. III: the act is Law 213/2022, not Law 86/2014 cited inside the new text."""
    text = (
        "Art. III. \u2013 Articolul 9 din Legea zootehniei nr. 213/2022"
        " (Monitorul Oficial al Republicii Moldova,"
        " 2022, nr. 267-273, art. 556), cu modificările ulterioare, se completează cu alineatul (3)"
        " cu următorul cuprins:\n"
        "„(3) Evaluarea se face potrivit Legii nr. 86/2014 privind evaluarea impactului asupra mediului.”\n"
    )
    result = parse(text, ParseContext(source_act="proiect-2026-251"))
    assert [(o.op, o.target) for o in result.ops] == [("insert", "md/lege-2022-213/art-9/alin-3")]


DASH = "\u2013"  # the en dash of `iar textul „...” - cu textul „...”`, as the gazette prints it
UC = "unități convenționale"
CHAINED = (
    f"Art. III. {DASH} Codul penal al Republicii Moldova nr. 985-XV din 18 aprilie 2002 se modifică "
    "după cum urmează:\n"
    f"8. Articolul 326: în sancțiunea alineatului (1), textul „de la 500 la 1500 {UC}” se substituie cu "
    f"textul „de la 2000 la 3000 {UC}”, iar textul „de la 2000 la 4000 {UC}” {DASH} cu textul "
    f"„de la 4000 la 6000 {UC}”; în sancțiunea alineatului (1¹), textul „de la 500 la 1500 {UC}” se "
    f"substituie cu textul „de la 2000 la 3000 {UC}”, iar textul „de la 2000 la 4000 {UC}” {DASH} cu "
    f"textul „de la 3000 la 5000 {UC}”;\n"
    "9. Articolul 134¹²: la alineatul (2), textul „pînă la 1,0” se substituie cu textul „pînă la 0,5”, "
    f"iar textul „pînă la 0,5” {DASH} cu textul „pînă la 0,3”.\n"
)
"""Law 326/2013, Art. III pct. 8 (shortened), and a chain on one unit: several substitutions a sentence."""


def test_chained_substitutions_become_one_operation_each_on_its_own_unit() -> None:
    result = parse(CHAINED, ParseContext(source_act="lege-2013-326", act="cp"))
    art_326 = [(str(o.target), o.find, o.text) for o in result.ops if "art-326" in str(o.target)]
    assert art_326 == [
        ("md/cp/art-326/alin-1", f"de la 500 la 1500 {UC}", f"de la 2000 la 3000 {UC}"),
        ("md/cp/art-326/alin-1", f"de la 2000 la 4000 {UC}", f"de la 4000 la 6000 {UC}"),
        ("md/cp/art-326/alin-1-1", f"de la 500 la 1500 {UC}", f"de la 2000 la 3000 {UC}"),
        ("md/cp/art-326/alin-1-1", f"de la 2000 la 4000 {UC}", f"de la 3000 la 5000 {UC}"),
    ]
    assert all("„" not in o.text and "”" not in o.text for o in result.ops if o.text)
    assert result.unparsed == []


def test_chained_substitutions_take_effect_together_on_the_old_text() -> None:
    """`„1,0” cu „0,5”, iar „0,5” cu „0,3”`: 0,5 becomes 0,3 first, so the new 0,5 is not changed again."""
    result = parse(CHAINED, ParseContext(source_act="lege-2013-326", act="cp"))
    chain = [(o.find, o.text) for o in result.ops if str(o.target) == "md/cp/art-134-12/alin-2"]
    assert chain == [("pînă la 0,5", "pînă la 0,3"), ("pînă la 1,0", "pînă la 0,5")]


def test_a_substitution_that_swallows_other_quotes_is_left_unparsed() -> None:
    text = (
        f"Art. I. {DASH} Codul penal al Republicii Moldova nr. 985-XV din 18 aprilie 2002 se modifică "
        "după cum urmează:\n1. Articolul 16: la alineatul (2), textul „2 ani” se substituie cu textul "
        "„3 ani” și după "
        "cuvintele „închisoare” se introduc cuvintele „sau amendă”.\n"
    )
    result = parse(text, ParseContext(source_act="lege-2024-1", act="cp"))
    assert result.ops == []
    assert [u.reason for u in result.unparsed] == ["several changes in one sentence"]


LAW_255_2025_ART_91 = (
    f"Art. I. {DASH} Codul penal al Republicii Moldova nr. 985/2002 se modifică după cum urmează:\n"
    "1. La articolul 91:\n"
    "articolul se completează cu alineatele (5¹) și (6³) cu\n"
    "următorul cuprins:\n"
    "„(5¹) Aplicând liberarea condiționată de pedeapsă\n"
    "înainte de termen în condițiile alin. (5) din prezentul articol,\n"
    "instanța de judecată dispune aplicarea unei perioade de\n"
    "probațiune.”\n"
    "„(6³) Prevederile alin. (1), (3), (4) și (6) nu se aplică\n"
    "persoanei condamnate la detențiune pe viață a cărei\n"
    "pedeapsă a fost comutată în închisoare potrivit actului de\n"
    "amnistie sau grațiere.”\n"
)
"""Law 255/2025 art. I pct. 2: two new paragraphs, each in its own quotes, whose numbers do not follow."""


def test_units_inserted_in_separate_quotes_each_go_after_their_own_previous_number() -> None:
    """(6³) follows (6²) by its number, not (5¹): the replay places it among the siblings in force."""
    result = parse(LAW_255_2025_ART_91, ParseContext(source_act="lege-2025-255", act="cp"))
    assert result.unparsed == []
    assert [(str(o.target), o.position, o.text) for o in result.ops] == [
        (
            "md/cp/art-91/alin-5-1",
            Position(after="md/cp/art-91/alin-5"),
            "(5¹) Aplicând liberarea condiționată de pedeapsă înainte de termen în condițiile alin. (5) "
            "din prezentul articol, instanța de judecată dispune aplicarea unei perioade de probațiune.",
        ),
        (
            "md/cp/art-91/alin-6-3",
            Position(after="md/cp/art-91/alin-6-2"),
            "(6³) Prevederile alin. (1), (3), (4) și (6) nu se aplică persoanei condamnate la detențiune "
            "pe viață a cărei pedeapsă a fost comutată în închisoare potrivit actului de amnistie sau "
            "grațiere.",
        ),
    ]


def test_words_deleted_with_the_verb_on_the_next_line() -> None:
    """Law 136/2024 art. I pct. 7 (numbered 1 here): a line break between the quoted words and `se exclud`."""
    text = (
        f"Art. I. {DASH} Codul penal al Republicii Moldova nr. 985/2002 se modifică după cum urmează:\n"
        "1. La articolul 71 alineatul (3), cuvintele „femeilor și”\n"
        "se exclud.\n"
        "2. La articolul 72:\n"
        "la alineatul (3), textul „ușoare,” se exclude;\n"
        "alineatul (4) se abrogă.\n"
    )
    result = parse(text, ParseContext(source_act="lege-2024-136", act="cp"))
    assert result.unparsed == []
    assert [(o.op, str(o.target), o.find) for o in result.ops] == [
        ("delete_words", "md/cp/art-71/alin-3", "femeilor și"),
        ("delete_words", "md/cp/art-72/alin-3", "ușoare,"),
        ("repeal", "md/cp/art-72/alin-4", None),
    ]
