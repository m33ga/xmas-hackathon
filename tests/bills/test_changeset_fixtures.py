"""The change set fixtures (tests/fixtures/changesets) stay valid against contract 4."""

from pathlib import Path

import pytest

from coliziune.contracts import ChangeSet

FIXTURES = Path(__file__).parents[1] / "fixtures" / "changesets"
FILES = sorted(FIXTURES.glob("*.json"))


def test_three_fixtures_exist() -> None:
    assert len(FILES) >= 3


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_fixture_is_a_valid_change_set(path: Path) -> None:
    change_set = ChangeSet.model_validate_json(path.read_text(encoding="utf-8"))
    assert ChangeSet.model_validate_json(change_set.model_dump_json()) == change_set


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_fixture_text_uses_comma_below(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert not set(text) & set("şţŞŢ"), "use ș and ț with comma below"
