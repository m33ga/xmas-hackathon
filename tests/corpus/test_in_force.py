"""When an amending law takes effect."""

from datetime import date

from coliziune.corpus.in_force import in_force

PUBLISHED = date(2012, 2, 3)


def test_on_publication() -> None:
    text = "Art. II. \u2013 Prezenta lege intră în vigoare la data publicării în Monitorul Oficial."
    assert in_force(text, PUBLISHED).on == PUBLISHED
    assert in_force(text, PUBLISHED).basis == "publication"


def test_on_a_date_it_sets() -> None:
    text = "Art. III. \u2013 Prezenta lege intră în vigoare la 1 ianuarie 2013."
    result = in_force(text, PUBLISHED)
    assert (result.on, result.basis) == (date(2013, 1, 1), "date")
    assert in_force("Legea intră în vigoare la data de 14 decembrie 2018.", PUBLISHED).on == date(
        2018, 12, 14
    )


def test_after_a_period() -> None:
    assert in_force(
        "Prezenta lege intră în vigoare la expirarea a 3 luni de la data publicării.", PUBLISHED
    ).on == date(2012, 5, 3)
    assert in_force("intră în vigoare după 30 de zile de la data publicării", PUBLISHED).on == date(
        2012, 3, 4
    )
    assert in_force(
        "intră în vigoare în termen de o lună de la data publicării", date(2012, 1, 31)
    ).on == date(2012, 2, 29)


def test_default_and_exceptions() -> None:
    assert in_force("Parlamentul adoptă prezenta lege organică.", PUBLISHED).basis == "default (publication)"
    text = (
        "Prezenta lege intră în vigoare la data publicării, cu excepția art. I pct. 5,"
        " care intră în vigoare la 1 iulie 2012."
    )
    result = in_force(text, PUBLISHED)
    assert (result.on, result.exceptions) == (PUBLISHED, True)
