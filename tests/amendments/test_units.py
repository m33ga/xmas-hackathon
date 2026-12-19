"""Unit references and act names as written in amending laws."""

import pytest

from coliziune.amendments.units import find_act, find_unit_refs, previous_sibling, written


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("articolul 134²¹", [("art", ("134-21",))]),
        ("alineatele (4) și (5)", [("alin", ("4", "5"))]),
        ("articolele 73¹-73⁵", [("art", ("73-1", "73-2", "73-3", "73-4", "73-5"))]),
        ("lit. c)-g)", [("lit", ("c", "d", "e", "f", "g"))]),
        ("La articolul 112 alineatul (1), litera b)", [("art", ("112",)), ("alin", ("1",)), ("lit", ("b",))]),
        ("se introduce alin.(2¹)", [("alin", ("2-1",))]),
        ("litera a¹)", [("lit", ("a-1",))]),
        ("articolul se completează", []),
    ],
)
def test_find_unit_refs(text: str, expected: list[tuple[str, tuple[str, ...]]]) -> None:
    assert [(r.kind, r.values) for r in find_unit_refs(text)] == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [("190-1", "190"), ("190-2", "190-1"), ("6", "5"), ("1", None), ("b", "a"), ("a", None)],
)
def test_previous_sibling(value: str, expected: str | None) -> None:
    assert previous_sibling(value) == expected


def test_written() -> None:
    assert [written("art", "190-1"), written("alin", "2-1"), written("lit", "a-1")] == ["190¹", "(2¹)", "a¹)"]


@pytest.mark.parametrize(
    ("text", "act"),
    [
        ("Codul penal al Republicii Moldova nr. 985/2002", "cp"),
        ("Codul de procedură penală din Republica Moldova nr. 122/2003", "cpp"),
        ("Articolul 58 din Legea nr. 325/2025 privind achizițiile publice", "lege-2025-325"),
        ("Codul de executare al Republicii Moldova nr. 443/2004", None),
    ],
)
def test_find_act(text: str, act: str | None) -> None:
    assert find_act(text) == act
