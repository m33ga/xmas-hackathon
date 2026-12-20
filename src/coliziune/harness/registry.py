"""Builds Pydantic AI models from the model registry (contract 8)."""

import os
from pathlib import Path

import httpx
from dotenv import load_dotenv
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.profiles import ModelProfile
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings

from coliziune.contracts import ModelEntry, ModelRegistry, load_registry
from coliziune.harness.errors import ModelUnavailable

DEFAULT_REGISTRY = Path("config/models.yaml")

# Local servers ignore the key, but the OpenAI client refuses to start without one.
_LOCAL_API_KEY = "local"

MAX_OUTPUT_TOKENS = 4096
"""Cap on one model answer, the same for every model (fairness, docs/evaluation.md). A review is about a
thousand tokens. Without a cap, a small model that never stops repeating itself runs until the context is
full: half an hour on a 6 GB GPU. The run then fails, or the model is asked again to answer with the tool."""


def default_registry_path() -> Path:
    load_dotenv()
    return Path(os.environ.get("MODEL_REGISTRY", DEFAULT_REGISTRY))


def load_models(path: Path | str | None = None) -> ModelRegistry:
    return load_registry(path or default_registry_path())


def served_models(entry: ModelEntry, timeout: float = 5.0) -> list[str]:
    """The model names the entry's server reports (GET {endpoint}/models).

    Raises ModelUnavailable if the server does not answer or does not speak the OpenAI API.
    """
    url = entry.endpoint.rstrip("/") + "/models"
    try:
        response = httpx.get(url, timeout=timeout, headers={"Authorization": f"Bearer {_LOCAL_API_KEY}"})
        response.raise_for_status()
        return [str(item["id"]) for item in response.json()["data"]]
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        raise ModelUnavailable(
            f"model server at {entry.endpoint} did not answer GET /models ({error})"
        ) from error


def build_model(entry: ModelEntry) -> OpenAIChatModel:
    """An OpenAI-compatible chat model for one registry entry. No code path depends on the model's name."""
    provider = OpenAIProvider(base_url=entry.endpoint, api_key=_LOCAL_API_KEY)
    settings = ModelSettings(temperature=entry.temperature, max_tokens=MAX_OUTPUT_TOKENS)
    if entry.timeout is not None:  # a slow machine waits longer for one answer
        settings["timeout"] = entry.timeout
    # Prompted JSON goes without `response_format`: LM Studio refuses OpenAI's `json_object` with HTTP 400,
    # and the answer is validated against the schema anyway.
    profile = ModelProfile(supports_json_object_output=False)
    return OpenAIChatModel(entry.model, provider=provider, settings=settings, profile=profile)
