"""Builds Pydantic AI models from the model registry (contract 8)."""

import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings

from coliziune.contracts import ModelEntry, ModelRegistry, load_registry

DEFAULT_REGISTRY = Path("config/models.yaml")

# Local servers ignore the key, but the OpenAI client refuses to start without one.
_LOCAL_API_KEY = "local"


def default_registry_path() -> Path:
    load_dotenv()
    return Path(os.environ.get("MODEL_REGISTRY", DEFAULT_REGISTRY))


def load_models(path: Path | str | None = None) -> ModelRegistry:
    return load_registry(path or default_registry_path())


def build_model(entry: ModelEntry) -> OpenAIChatModel:
    """An OpenAI-compatible chat model for one registry entry. No code path depends on the model's name."""
    provider = OpenAIProvider(base_url=entry.endpoint, api_key=_LOCAL_API_KEY)
    settings = ModelSettings(temperature=entry.temperature)
    return OpenAIChatModel(entry.model, provider=provider, settings=settings)
