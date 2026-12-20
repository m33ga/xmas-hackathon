"""The one embedding model of the corpus (docs/architecture.md: bge-m3, 1024 dimensions).

Chunks (`coliziune corpus index`) and search queries (`search_semantic`) must be embedded by the same model,
so both use this module. The model is reached through an OpenAI-compatible `/v1/embeddings` endpoint, the
same way chat models are: LM Studio serves bge-m3, and so does the llama.cpp server with its GGUF file.

Settings (environment or `.env`): `EMBEDDINGS_URL` (default `http://127.0.0.1:1234/v1`: LM Studio, next to
the chat model) and `EMBEDDINGS_MODEL` (default `text-embedding-bge-m3`, the name LM Studio gives
https://huggingface.co/ggml-org/bge-m3-Q8_0-GGUF; set it to the name your server expects).
"""

import math
import os
from collections.abc import Sequence
from typing import Protocol

import httpx
from dotenv import load_dotenv

DIMENSIONS = 1024
"""Width of the `chunk.embedding` column (contract 2)."""
DEFAULT_URL = "http://127.0.0.1:1234/v1"
DEFAULT_MODEL = "text-embedding-bge-m3"


class EmbeddingError(Exception):
    """The embedding server is unreachable or answered with something unexpected."""


class Embedder(Protocol):
    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class HttpEmbedder:
    """bge-m3 behind an OpenAI-compatible endpoint. Vectors are returned normalised to length 1."""

    def __init__(
        self,
        url: str | None = None,
        model: str | None = None,
        *,
        http: httpx.Client | None = None,
        batch_size: int = 16,
    ) -> None:
        load_dotenv()
        self.url = (url or os.environ.get("EMBEDDINGS_URL") or DEFAULT_URL).rstrip("/")
        self.model = model or os.environ.get("EMBEDDINGS_MODEL") or DEFAULT_MODEL
        self._http = http or httpx.Client(timeout=httpx.Timeout(300.0))
        self._batch_size = batch_size

    def __enter__(self) -> "HttpEmbedder":
        return self

    def __exit__(self, *_: object) -> None:
        self._http.close()

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch_size):
            vectors += self._batch(list(texts[start : start + self._batch_size]))
        return vectors

    def _batch(self, texts: list[str]) -> list[list[float]]:
        try:
            response = self._http.post(f"{self.url}/embeddings", json={"model": self.model, "input": texts})
        except httpx.TransportError as error:
            raise EmbeddingError(f"embedding server at {self.url} unreachable: {error}") from error
        if response.status_code >= 400:
            raise EmbeddingError(f"embedding server: HTTP {response.status_code} {response.text[:200]}")
        try:
            data = sorted(response.json()["data"], key=lambda item: item["index"])
            vectors = [normalised(item["embedding"]) for item in data]
        except (ValueError, KeyError, TypeError) as error:
            raise EmbeddingError("embedding server: unexpected answer") from error
        if len(vectors) != len(texts) or any(len(v) != DIMENSIONS for v in vectors):
            raise EmbeddingError(
                f"expected {len(texts)} vectors of {DIMENSIONS} dimensions from {self.model}"
            )
        return vectors


def normalised(vector: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector))
    return [x / norm for x in vector] if norm else list(vector)


def as_pgvector(vector: Sequence[float]) -> str:
    """The text form pgvector reads: `[0.1,0.2,...]`."""
    return "[" + ",".join(f"{x:.7g}" for x in vector) + "]"
