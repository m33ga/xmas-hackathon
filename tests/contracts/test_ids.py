from datetime import date

import pytest

from coliziune.contracts import (
    ProvisionId,
    Unit,
    is_provision_id,
    normalize_unit_value,
    parse_version_id,
    provision_id,
    version_id,
)

VALID_IDS = [
    "md/cp/art-326/alin-1",
    "md/cp/art-106-1/alin-2",
    "md/cf/art-102/alin-10/lit-e",
    "md/cpp/art-1",
    "md/const/art-20/alin-1-1",
    "md/lege-2024-1/art-3/pct-5",
    "md/hp-2023-48/pct-3",
    "md/cc/art-5/lit-b-1",
]


@pytest.mark.parametrize("value", VALID_IDS)
def test_parse_round_trip(value: str) -> None:
    assert str(ProvisionId.parse(value)) == value
    assert is_provision_id(value)


@pytest.mark.parametrize(
    "value",
    [
        "",
        "cp/art-326",
        "md/cp",
        "md/cp/",
        "md/xx/art-1",
        "md/lege-24-1/art-1",
        "md/CP/art-1",
        "md/cp/art-0",
        "md/cp/art-01",
        "md/cp/art-326/",
        "md/cp/art-326/alin-1/alin-2",
        "md/cp/alin-1/art-326",
        "md/cp/articol-326",
        "md/cp/art-106¹",
        "md/cp/art-106-1-1",
        "md/cp/lit-1",
        "md/cp/art-a",
        "ro/cp/art-1",
        "md/cp/art-326@2024-01-25",
    ],
)
def test_invalid_ids_rejected(value: str) -> None:
    assert not is_provision_id(value)
    with pytest.raises(ValueError):
        ProvisionId.parse(value)


def test_parts() -> None:
    pid = ProvisionId.parse("md/cf/art-102/alin-10/lit-e")
    assert pid.act == "cf"
    assert pid.units == (Unit("art", "102"), Unit("alin", "10"), Unit("lit", "e"))
    assert pid.leaf == Unit("lit", "e")
    assert str(pid.parent) == "md/cf/art-102/alin-10"
    assert str(pid.parent.parent) == "md/cf/art-102"
    assert pid.parent.parent.parent is None


def test_child() -> None:
    pid = ProvisionId.parse("md/cp/art-326")
    assert str(pid.child("alin", "(1¹)")) == "md/cp/art-326/alin-1-1"
    assert str(pid.child("alin", 2).child("lit", "b)")) == "md/cp/art-326/alin-2/lit-b"


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"art": "106^1", "alin": "2"}, "md/cp/art-106-1/alin-2"),
        ({"art": "106¹", "alin": "(1¹)"}, "md/cp/art-106-1/alin-1-1"),
        ({"art": 326, "alin": 1}, "md/cp/art-326/alin-1"),
        ({"art": "106-1"}, "md/cp/art-106-1"),
        ({"art": "201¹²"}, "md/cp/art-201-12"),
        ({"art": "16", "lit": "b)"}, "md/cp/art-16/lit-b"),
        ({"art": "5", "pct": "3)", "lit": "a¹)"}, "md/cp/art-5/pct-3/lit-a-1"),
    ],
)
def test_build_from_citation(kwargs: dict[str, str | int], expected: str) -> None:
    assert str(provision_id("cp", **kwargs)) == expected


@pytest.mark.parametrize(
    ("act", "kwargs"),
    [("cp", {}), ("cp", {"art": "abc"}), ("cp", {"lit": "1"}), ("zz", {"art": 1}), ("cp", {"art": "0"})],
)
def test_build_rejects_bad_input(act: str, kwargs: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        provision_id(act, **kwargs)


def test_normalize_superscripts() -> None:
    assert normalize_unit_value("art", "106¹") == "106-1"
    assert normalize_unit_value("alin", " (1¹) ") == "1-1"
    assert normalize_unit_value("lit", "B)") == "b"


def test_version_id_round_trip() -> None:
    pid = ProvisionId.parse("md/cp/art-326/alin-1")
    vid = version_id(pid, date(2024, 1, 25))
    assert vid == "md/cp/art-326/alin-1@2024-01-25"
    assert version_id("md/cp/art-326/alin-1", date(2024, 1, 25)) == vid
    assert pid.version(date(2024, 1, 25)) == vid
    assert parse_version_id(vid) == (pid, date(2024, 1, 25))


@pytest.mark.parametrize(
    "value",
    [
        "md/cp/art-326/alin-1",
        "md/cp/art-326/alin-1@",
        "md/cp/art-326/alin-1@2024-1-25",
        "md/cp/art-326/alin-1@2024-02-30",
        "md/cp/art-326@2024-01-25T00:00",
        "md/zz/art-326@2024-01-25",
    ],
)
def test_invalid_version_ids(value: str) -> None:
    with pytest.raises(ValueError):
        parse_version_id(value)


def test_version_id_rejects_bad_provision() -> None:
    with pytest.raises(ValueError):
        version_id("md/cp/nope", date(2024, 1, 25))


def test_provision_id_is_hashable_value() -> None:
    a = ProvisionId.parse("md/cp/art-1")
    b = provision_id("cp", art=1)
    assert a == b
    assert len({a, b}) == 1
