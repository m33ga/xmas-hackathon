import pytest
from pydantic import ValidationError

from coliziune.contracts import ModelEntry, ModelRegistry


def entry(model_id: str) -> ModelEntry:
    return ModelEntry(
        id=model_id,
        endpoint="http://localhost:1234/v1",
        model="m",
        tool_calling="native",
        context=1,
        temperature=0,
    )


def test_default_model_is_the_named_one_or_the_first():
    assert ModelRegistry(models=[entry("a"), entry("b")], hardware="h").default_entry.id == "a"
    assert ModelRegistry(models=[entry("a"), entry("b")], default="b", hardware="h").default_entry.id == "b"


def test_default_must_be_a_registered_model():
    with pytest.raises(ValidationError):
        ModelRegistry(models=[entry("a")], default="z", hardware="h")
