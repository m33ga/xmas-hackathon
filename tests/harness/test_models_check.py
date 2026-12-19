"""`coliziune models check` against the scripted model server."""

from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from coliziune.cli import app
from coliziune.harness import load_models
from coliziune.harness.fake_model import MODEL_NAME, start_in_thread


def write_registry(path: Path, endpoint: str, model: str) -> Path:
    registry = {
        "models": [
            {
                "id": "local",
                "endpoint": endpoint,
                "model": model,
                "tool_calling": "native",
                "context": 8192,
                "temperature": 0.1,
            }
        ],
        "hardware": "test",
    }
    file = path / "models.yaml"
    file.write_text(yaml.safe_dump(registry), encoding="utf-8")
    return file


@pytest.fixture
def fake_url():
    server, url = start_in_thread()
    yield url
    server.shutdown()


def check(registry: Path, monkeypatch, *args: str):
    monkeypatch.setenv("MODEL_REGISTRY", str(registry))
    return CliRunner().invoke(app, ["models", "check", *args])


def test_a_loaded_model_passes(tmp_path, monkeypatch, fake_url):
    result = check(write_registry(tmp_path, fake_url, MODEL_NAME), monkeypatch, "--model", "local")
    assert result.exit_code == 0, result.output
    assert f"ok: local -> {MODEL_NAME}" in result.stdout


def test_a_model_the_server_does_not_serve_fails_and_lists_what_it_serves(tmp_path, monkeypatch, fake_url):
    result = check(write_registry(tmp_path, fake_url, "qwen/qwen3-4b"), monkeypatch)
    assert result.exit_code == 1
    assert "does not serve 'qwen/qwen3-4b'" in result.stderr
    assert MODEL_NAME in result.stderr


def test_a_server_that_is_down_fails(tmp_path, monkeypatch):
    server, url = start_in_thread()
    server.shutdown()
    server.server_close()
    result = check(write_registry(tmp_path, url, MODEL_NAME), monkeypatch)
    assert result.exit_code == 1
    assert "Is the model server running?" in result.stderr


def test_the_shipped_registry_loads_with_its_default():
    registry = load_models(Path(__file__).parents[2] / "config" / "models.yaml")
    assert registry.default_entry.endpoint.startswith("http")
    assert {"fake-native", "fake-structured"} <= {entry.id for entry in registry.models}
