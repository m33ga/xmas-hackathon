"""Document kinds and the choice of the text document, on titles seen on the portal."""

import pytest

from coliziune.bills.documents import best_text_document, document_kind

SUFFIX = " - Proiectul de lege pentru modificarea Codului penal"


@pytest.mark.parametrize(
    ("title", "kind"),
    [
        ("Textul proiectului de act normativ (format editabil)" + SUFFIX, "editable"),
        ("Textul proiectului de act normativ (versiune integrală)" + SUFFIX, "integral"),
        ("Textul integral al proiectului de act normativ" + SUFFIX, "integral"),
        ("Textul de bază" + SUFFIX, "integral"),
        ("Proiect de act normativ final" + SUFFIX, "integral"),
        ("Act normativ adoptat - Lege pentru modificarea unor acte normative", "integral"),
        ("Aviz DGJ - Avizul juridic - 363/02/10/2026" + SUFFIX, "opinion"),
        ("Avizul Guvernului" + SUFFIX, "opinion"),
        ("Expertiza anticorupție" + SUFFIX, "opinion"),
        ("Avize  instituții", "opinion"),
        ("Sinteza obiecțiilor și propunerilor", "report"),
        ("Перевод основного текста" + SUFFIX, "other"),
        ("Полный текст проекта нормативного акта" + SUFFIX, "other"),
        ("Amendament - I.Talmazan", "other"),
        ("Declarație\xa0de\xa0compatibilitate" + SUFFIX, "other"),
    ],
)
def test_document_kind(title: str, kind: str) -> None:
    assert document_kind(title) == kind


def _docs(*titles: str) -> list[dict[str, str]]:
    return [{"Id": str(n), "Title": t + SUFFIX, "Url": f"u{n}"} for n, t in enumerate(titles)]


def test_editable_beats_integral_scan() -> None:
    docs = _docs(
        "Aviz DGJ",
        "Textul proiectului de act normativ (versiune integrală)",
        "Textul proiectului de act normativ (format editabil)",
    )
    assert best_text_document(docs)["Id"] == "2"


def test_adopted_law_beats_everything() -> None:
    docs = _docs(
        "Textul proiectului de act normativ (format editabil)",
        "Proiect de act normativ final",
        "Act normativ adoptat",
    )
    assert best_text_document(docs)["Id"] == "2"


def test_latest_of_the_same_rank_wins() -> None:
    docs = _docs("Textul de bază", "Textul de bază")
    assert best_text_document(docs)["Id"] == "1"


def test_no_text_document() -> None:
    assert best_text_document(_docs("Aviz DGJ", "Перевод основного текста")) is None
