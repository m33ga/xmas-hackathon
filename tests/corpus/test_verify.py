"""Reading register snapshots and comparing them with the corpus."""

from datetime import date

from coliziune.corpus.verify import Comparison, comparable, compare, report, snapshot_units

KNOWN = {
    "md/cp/art-16",
    "md/cp/art-16/alin-1",
    "md/cp/art-16/alin-2",
    "md/cp/art-134-1",
    "md/cp/art-134-1/alin-1",
    "md/cp/art-91",
    "md/cp/art-91/alin-1",
    "md/cp/art-91/alin-1-1",
    "md/cp/art-200",
}

SNAPSHOT = """CPM985/2002
PARTEA GENERALĂ
Capitolul II
Articolul 16. Clasificarea infracţiunilor
(1) Infracţiunile sînt clasificate.
[Art.16 al.(1) modificat prin LP163 din 20.07.17]
(2) Infracţiuni uşoare.
Articolul 1341.
Substanţe narcotice
(1) Prin substanţă se înţelege:
Articolul 153 - exclus
Capitolul VIII
Articolul 91. Liberarea condiţionată
(1) Text.
(11) Text introdus.
PREŞEDINTELE PARLAMENTULUI
"""


def test_snapshot_units_decode_flat_superscripts_and_drop_notes() -> None:
    units = snapshot_units(SNAPSHOT, "cp", KNOWN)
    assert units["md/cp/art-16"] == (
        "Articolul 16. Clasificarea infracțiunilor\n(1) Infracțiunile sînt clasificate.\n(2) Infracțiuni"
        " ușoare."
    )
    assert units["md/cp/art-134-1"] == "Articolul 134¹. Substanțe narcotice\n(1) Prin substanță se înțelege:"
    assert units["md/cp/art-91/alin-1-1"] == "(1¹) Text introdus."
    assert "md/cp/art-153" not in units
    assert not any("Capitolul" in text or "PREŞEDINTELE" in text for text in units.values())


def test_compare_counts_identical_different_missing_and_extra() -> None:
    snapshot = {"md/cp/art-1": "Text a", "md/cp/art-2": "Text b", "md/cp/art-3": "Text c"}
    corpus = {"md/cp/art-1": "Text  a", "md/cp/art-2": "Text B", "md/cp/art-9": "Nou"}
    result = compare(snapshot, corpus, date(2016, 5, 13))
    assert (result.compared, result.identical) == (2, 1)
    assert (result.different, result.missing, result.extra) == (
        ["md/cp/art-2"],
        ["md/cp/art-3"],
        ["md/cp/art-9"],
    )
    assert result.rate == 0.5
    assert comparable("până la  ani ş") == comparable("pînă la ani ș")


def test_report_has_one_row_per_snapshot() -> None:
    text = report([Comparison(date(2016, 5, 13), 10, 9, ["md/cp/art-2"], [], [])], "Codul penal")
    assert "| 2016-05-13 | 10 | 9 | 90.0% | 1 | 0 | 0 |" in text
    assert "- `md/cp/art-2`" in text
