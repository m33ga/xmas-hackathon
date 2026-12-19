from pathlib import Path

import pytest
from pydantic import ValidationError

from coliziune.contracts import load_registry
from tests.contracts.examples import REGISTRY_YAML


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "models.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_load_example_registry(tmp_path: Path) -> None:
    registry = load_registry(write(tmp_path, REGISTRY_YAML))
    entry = registry.get("qwen3-8b-q4")
    assert entry.endpoint == "http://localhost:1234/v1"
    assert entry.model == "qwen/qwen3-8b"
    assert entry.tool_calling == "native"
    assert entry.context == 32768
    assert entry.temperature == 0.1
    assert entry.notes == "Q4_K_M, LM Studio"
    assert registry.hardware == "fill in: CPU, GPU, VRAM, RAM"
    with pytest.raises(KeyError):
        registry.get("missing")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("tool_calling: native", "tool_calling: json"),
        ("endpoint: http://localhost:1234/v1", "endpoint: localhost:1234"),
        ("context: 32768", "context: 0"),
        ("    notes: Q4_K_M, LM Studio", "    notes: x\n    quant: q4"),
        ('hardware: "fill in: CPU, GPU, VRAM, RAM"', ""),
    ],
)
def test_invalid_registry(tmp_path: Path, old: str, new: str) -> None:
    assert old in REGISTRY_YAML
    with pytest.raises(ValidationError):
        load_registry(write(tmp_path, REGISTRY_YAML.replace(old, new)))


def test_duplicate_ids_rejected(tmp_path: Path) -> None:
    entry = REGISTRY_YAML.split("hardware:")[0].removeprefix("models:\n")
    text = f"models:\n{entry}{entry}hardware: x\n"
    with pytest.raises(ValidationError, match="duplicate"):
        load_registry(write(tmp_path, text))
