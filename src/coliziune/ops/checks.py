"""Is everything a review needs up? For `ops check`, the daily pipeline's `preflight` step and `ops up`.

Each check answers on its own and never raises: a night with a server down shows in the run log as a failed
`preflight` step with the reason, instead of reviews that stay queued for no visible reason.
"""

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

import httpx
import psycopg

from coliziune.contracts.registry import ModelRegistry
from coliziune.db import connect
from coliziune.harness import loop

CheckName = Literal["db", "model", "tools", "embeddings"]
CHECKS: tuple[CheckName, ...] = ("db", "model", "tools", "embeddings")


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str

    def line(self) -> str:
        return f"{'ok' if self.ok else 'FAIL':4} {self.name:10} {self.detail}"


def check_db() -> Check:
    try:
        with connect() as conn:
            row = conn.execute(
                "select (select count(*) from provision), (select count(*) from chunk),"
                " (select count(*) from review where status = 'queued')"
            ).fetchone()
    except psycopg.Error as error:
        first = str(error).strip().splitlines()[0] if str(error).strip() else type(error).__name__
        return Check("db", False, f"{first}; start it with `docker compose up -d --wait` and `db migrate`")
    provisions, chunks, queued = row if row else (0, 0, 0)
    return Check("db", True, f"{provisions} provisions, {chunks} chunks, {queued} reviews queued")


def check_model(registry: ModelRegistry, model_id: str | None = None) -> Check:
    from coliziune.harness.errors import ModelUnavailable
    from coliziune.harness.registry import served_models

    try:
        entry = registry.get(model_id) if model_id else registry.default_entry
    except KeyError:
        return Check("model", False, f"no model {model_id!r} in the registry")
    try:
        served = served_models(entry)
    except ModelUnavailable as error:
        return Check("model", False, f"{error}; is the model server running?")
    if entry.model not in served:
        return Check(
            "model", False, f"{entry.endpoint} does not serve {entry.model!r}: load it, e.g. `lms load`"
        )
    return Check("model", True, f"{entry.id} -> {entry.model} at {entry.endpoint}")


def check_tools(url: str | None = None, timeout: float = 10.0) -> Check:
    """The MCP tool server answers `list_tools` at TOOLS_URL."""
    from coliziune.harness.retrieval import tools_url

    url = url or tools_url()
    try:
        names = loop.run(asyncio.wait_for(_list_tools(url), timeout))
    except Exception as error:
        reason = str(error) or type(error).__name__
        return Check(
            "tools", False, f"no MCP tool server at {url} ({reason}); `coliziune tools serve --http`"
        )
    return Check("tools", True, f"{url}: {', '.join(sorted(names))}")


async def _list_tools(url: str) -> list[str]:
    from pydantic_ai.mcp import MCPToolset

    toolset = MCPToolset(url)
    async with toolset:
        return [tool.name for tool in await toolset.list_tools()]


def check_embeddings() -> Check:
    """The embedding model of the corpus (EMBEDDINGS_URL, EMBEDDINGS_MODEL) answers with a vector."""
    from coliziune.embeddings import EmbeddingError, HttpEmbedder

    with HttpEmbedder(http=httpx.Client(timeout=httpx.Timeout(30.0))) as embedder:
        try:
            embedder.embed(["verificare"])
        except EmbeddingError as error:
            return Check("embeddings", False, f"{error}; load it, e.g. `lms load {embedder.model}`")
        return Check("embeddings", True, f"{embedder.model} at {embedder.url}")


def run_checks(
    names: Sequence[CheckName], registry: Callable[[], ModelRegistry], model_id: str | None = None
) -> list[Check]:
    """The named checks, in the order of CHECKS."""
    results: list[Check] = []
    for name in CHECKS:
        if name not in names:
            continue
        if name == "db":
            results.append(check_db())
        elif name == "model":
            results.append(check_model(registry(), model_id))
        elif name == "tools":
            results.append(check_tools())
        else:
            results.append(check_embeddings())
    return results
