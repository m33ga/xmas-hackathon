import pytest

from coliziune.contracts import ACT_CODES, is_act_id, numbered_act_id, validate_act_id


def test_act_codes_table() -> None:
    assert set(ACT_CODES) == {"cp", "cpp", "cc", "cf", "const"}
    assert ACT_CODES["cpp"] == "Codul de procedură penală"
    assert ACT_CODES["cc"] == "Codul contravențional"


@pytest.mark.parametrize("value", ["cp", "const", "lege-2024-1", "hp-2023-48"])
def test_valid_act_ids(value: str) -> None:
    assert is_act_id(value)
    assert validate_act_id(value) == value


@pytest.mark.parametrize(
    "value", ["", "xx", "CP", "lege-24-1", "lege-2024-0", "lege-2024", "2024-1", "lege_2024_1"]
)
def test_invalid_act_ids(value: str) -> None:
    assert not is_act_id(value)
    with pytest.raises(ValueError):
        validate_act_id(value)


def test_numbered_act_id() -> None:
    assert numbered_act_id("lege", 2024, 1) == "lege-2024-1"
    assert numbered_act_id("HP", 2023, "48") == "hp-2023-48"
    with pytest.raises(ValueError):
        numbered_act_id("lege", 24, 1)
