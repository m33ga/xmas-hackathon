"""Builds Pydantic AI models from the model registry (contract 8)."""

import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from pydantic_ai.messages import ModelResponse, TextPart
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


class LocalChatModel(OpenAIChatModel):
    """An OpenAI-compatible chat model for small local models, whatever the model.

    - It sends at most one system message, first. Pydantic AI may send the instructions and the output
      format as several system messages, some of them later in the conversation. Chat templates that
      require alternating user and assistant turns after one optional system message (Gemma's, for
      example) make LM Studio refuse such a request with HTTP 400 (`single_system_message`).
    - A JSON answer followed only by stray closing brackets (`...]}}}}`, which small models write
      repeatedly, even after being told) is cut after the complete JSON value (`trim_json_tail`). Nothing
      else of the answer is changed, so a wrong or invented field still fails validation or grounding.
    """

    async def _map_messages(self, messages: Sequence[Any], *args: Any, **kwargs: Any) -> list[Any]:
        return single_system_message(await super()._map_messages(messages, *args, **kwargs))

    def _process_response(self, response: Any, *args: Any, **kwargs: Any) -> ModelResponse:
        result = super()._process_response(response, *args, **kwargs)
        for part in result.parts:
            if isinstance(part, TextPart):
                part.content = trim_json_tail(part.content)
        return result


def trim_json_tail(text: str) -> str:
    """The text without trailing closing brackets after one complete JSON object, else unchanged."""
    start = len(text) - len(text.lstrip())
    if not text[start:].startswith("{"):
        return text
    try:
        _, end = json.JSONDecoder().raw_decode(text, start)
    except ValueError:
        return text
    tail = text[end:]
    if tail.strip() and not tail.strip().strip("}]").strip():
        return text[:end]
    return text


def single_system_message(messages: list[Any]) -> list[Any]:
    """Join the system messages at the start into one; a later system message goes in front of the user
    message after it, where it applies, and becomes a user message when none follows."""
    if not all(m.get("role") != "system" or isinstance(m.get("content"), str) for m in messages):
        return messages
    count = 0
    while count < len(messages) and messages[count].get("role") == "system":
        count += 1
    out: list[Any] = []
    if count:
        out.append({"role": "system", "content": "\n\n".join(m["content"] for m in messages[:count])})
    pending: list[str] = []
    for message in messages[count:]:
        if message.get("role") == "system":
            pending.append(message["content"])
            continue
        if pending and message.get("role") == "user" and isinstance(message.get("content"), str):
            message = {**message, "content": "\n\n".join([*pending, message["content"]])}
            pending = []
        elif pending:
            out.append({"role": "user", "content": "\n\n".join(pending)})
            pending = []
        out.append(message)
    if pending:
        out.append({"role": "user", "content": "\n\n".join(pending)})
    return out


def build_model(entry: ModelEntry) -> OpenAIChatModel:
    """An OpenAI-compatible chat model for one registry entry. No code path depends on the model's name."""
    provider = OpenAIProvider(base_url=entry.endpoint, api_key=_LOCAL_API_KEY)
    settings = ModelSettings(temperature=entry.temperature, max_tokens=MAX_OUTPUT_TOKENS)
    if entry.timeout is not None:  # a slow machine waits longer for one answer
        settings["timeout"] = entry.timeout
    # Prompted JSON goes without `response_format`: LM Studio refuses OpenAI's `json_object` with HTTP 400,
    # and the answer is validated against the schema anyway.
    profile = ModelProfile(supports_json_object_output=False)
    return LocalChatModel(entry.model, provider=provider, settings=settings, profile=profile)
