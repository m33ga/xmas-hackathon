import json
from pathlib import Path

import pytest

from coliziune.tools.checks.penalty import Penalty, max_penalty

FIXTURES = Path(__file__).parents[2] / "fixtures"


def fixture_op_text(change_set: str, index: int = 0) -> str:
    data = json.loads((FIXTURES / "changesets" / f"{change_set}.json").read_text(encoding="utf-8"))
    return data["ops"][index]["text"]


def test_art_326_penalty_cut_fixture():
    text = fixture_op_text("manual-cp-326-penalty-cut")

    assert max_penalty(text) == Penalty(max_prison_months=60)


@pytest.mark.parametrize(
    ("text", "months"),
    [
        pytest.param(
            # art. 326 alin. (1) as printed in 2009 (MO 72-74/2009, WS1 corpus fixture): old spelling "pînă"
            "(1) Primirea sau extorcarea de bani, titluri de valoare, alte bunuri sau avantaje patrimoniale, "
            "acceptarea de servicii, bunuri sau avantaje, personal sau prin mijlocitor, pentru sine sau "
            "pentru o altă persoană, săvîrșite intenționat de către o persoană care are influență sau care "
            "susține că are influență asupra unui funcționar, în scopul de a-l face să îndeplinească ori "
            "să nu îndeplinească acțiuni ce intră în obligațiile lui de serviciu, indiferent dacă asemenea "
            "acțiuni "
            "au fost sau nu săvîrșite,\n"
            "se pedepsesc cu amendă în mărime de la 500 la 1.500 unități convenționale sau cu închisoare de "
            "pînă la 3 ani.",
            36,
            id="2009-spelling-pina",
        ),
        pytest.param(
            # bill 363/2026, art. 190¹ alin. (1): the "privarea de dreptul" term must not count
            "se pedepsește cu amendă în mărime de la 850 la 1500 de unități\n"
            "convenționale sau cu închisoare de la 1 la 5 ani, în ambele cazuri cu privarea\n"
            "de dreptul de a ocupa anumite funcții sau de a exercita o anumită activitate\n"
            "pe un termen de până la 3 ani.",
            60,
            id="fine-or-prison-with-deprivation",
        ),
        pytest.param(
            # bill 363/2026, art. 284 alin. (2¹): "de ani" after numbers from 20
            "(2¹) Crearea, conducerea unei organizații criminale sau grup criminal\n"
            "organizat privind sustragerea bunurilor prin comunicații electronice,\n"
            "se pedepsesc cu închisoare de la 10 la 20 de ani.",
            240,
            id="plural-verb-de-ani",
        ),
        pytest.param(
            # bill 363/2026, art. 190¹ alin. (3): prison together with a fine
            "se pedepsesc cu închisoare de la 4 la 8 ani cu amendă în mărime de la\n"
            "5000 la 9000 de unități convenționale.",
            96,
            id="prison-and-fine",
        ),
        pytest.param(
            "se pedepsește cu amendă în mărime de până la 500 de unități convenționale "
            "sau cu închisoare de la 6 luni la 1 an.",
            12,
            id="months-to-one-year",
        ),
        pytest.param(
            "se pedepsește cu închisoare de până la 6 luni.",
            6,
            id="months-only",
        ),
        pytest.param(
            "se pedepsește cu închisoare pe un termen de până la 2 ani.",
            24,
            id="pe-un-termen",
        ),
    ],
)
def test_prison_term(text: str, months: int):
    penalty = max_penalty(text)

    assert penalty == Penalty(max_prison_months=months)
    assert penalty.custodial


def test_life_imprisonment_with_cedilla_letters():
    text = "se pedepseşte cu închisoare de la 16 la 20 de ani sau cu detenţiune pe viaţă."

    assert max_penalty(text) == Penalty(max_prison_months=240, life=True)


def test_legal_person_part_is_ignored():
    text = (
        "se pedepsește cu amendă în mărime de până la 1000 de unități convenționale sau cu închisoare "
        "de până la 3 ani, iar persoana juridică se pedepsește cu amendă în mărime de la 3000 la 5000 de "
        "unități convenționale cu privarea de dreptul de a exercita o anumită activitate pe un termen "
        "de la 2 la 5 ani."
    )

    assert max_penalty(text) == Penalty(max_prison_months=36)


def test_non_custodial_only():
    text = (
        "se pedepsește cu amendă în mărime de până la 500 de unități convenționale sau cu muncă "
        "neremunerată în folosul comunității de la 120 la 240 de ore."
    )

    penalty = max_penalty(text)

    assert penalty == Penalty(max_prison_months=None)
    assert not penalty.custodial


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(
            # bill 363/2026, art. 284 alin. (4): no sanction at all
            "(4) Este scutită de răspundere penală persoana, cu excepția organizatorului\n"
            "sau conducătorului organizațiilor criminale sau grupurilor criminale organizate",
            id="no-sanction",
        ),
        pytest.param(
            # bill 363/2026, art. 190¹ alin. (2) lit. a): the sanction sits in the parent paragraph
            "a) cu folosirea de documente false, înscrisuri false;",
            id="letter-without-sanction",
        ),
        pytest.param(
            "persoana juridică se pedepsește cu amendă în mărime de la 3000 la 5000 de unități "
            "convenționale.",
            id="legal-person-only",
        ),
        pytest.param(
            "se pedepsește cu închisoare pe termen nedeterminat.",
            id="unknown-prison-form",
        ),
        pytest.param(
            "se pedepsește cu închisoare de până la 5 ani sau cu închisoare pe termen nedeterminat.",
            id="one-term-unknown",
        ),
    ],
)
def test_nothing_is_guessed(text: str):
    assert max_penalty(text) is None
