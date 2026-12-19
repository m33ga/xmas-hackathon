"""Retrieval for rag mode: the harness, not the model, calls the MCP search tools and fuses the results.

Rag mode uses the same tools the model gets in harness mode, so the two modes differ only in who decides
what to look up. The harness reaches tools through MCP only, never by importing `coliziune.tools`.
"""

import os
from collections.abc import Iterable
from typing import Any

from dotenv import load_dotenv
from pydantic_ai.exceptions import ModelRetry
from pydantic_ai.mcp import MCPToolset

from coliziune.contracts import AmendmentOp, ChangeSet, SearchHit
from coliziune.harness.errors import ToolServerUnavailable
from coliziune.harness.prompts import citation
from coliziune.harness.results import as_list

DEFAULT_TOOLS_URL = "http://127.0.0.1:8765/mcp"
SEARCH_TOOLS = ("search_text", "search_semantic")
RRF_K = 60
"""Reciprocal rank fusion constant: score = sum over result lists of 1 / (RRF_K + rank)."""

MAX_QUERY_CHARS = 600


def tools_url() -> str:
    load_dotenv()
    return os.environ.get("TOOLS_URL", DEFAULT_TOOLS_URL)


def default_toolset() -> MCPToolset:
    return MCPToolset(tools_url())


def queries(change_set: ChangeSet) -> list[str]:
    """One query per operation: where it applies, and the words it adds or removes."""
    return [_query(op) for op in change_set.ops]


def _query(op: AmendmentOp) -> str:
    words = " ".join(part for part in (op.find, op.text) if part)
    return f"{citation(op.target)} {words}".strip()[:MAX_QUERY_CHARS]


def parse_hits(raw: Any) -> list[SearchHit]:
    return [SearchHit.model_validate(item) for item in as_list(raw)]


def fuse(result_lists: Iterable[list[SearchHit]], limit: int) -> list[SearchHit]:
    """Reciprocal rank fusion by version id; the best-ranked copy of each hit is kept."""
    scores: dict[str, float] = {}
    best: dict[str, SearchHit] = {}
    for hits in result_lists:
        for rank, hit in enumerate(hits, start=1):
            scores[hit.version] = scores.get(hit.version, 0.0) + 1.0 / (RRF_K + rank)
            best.setdefault(hit.version, hit)
    ranked = sorted(scores, key=lambda version: scores[version], reverse=True)
    return [
        best[version].model_copy(update={"score": round(scores[version], 6)}) for version in ranked[:limit]
    ]


async def retrieve(
    toolset: MCPToolset, change_set: ChangeSet, limit: int = 8, per_query: int = 10
) -> list[SearchHit]:
    """Top `limit` chunks for the change set, from both search tools, as of its base date."""
    as_of = change_set.base_date.isoformat()
    result_lists: list[list[SearchHit]] = []
    try:
        await toolset.__aenter__()
    except (RuntimeError, OSError) as error:
        raise ToolServerUnavailable(
            f"cannot reach the MCP tool server ({error}). Start it, or set TOOLS_URL (now {tools_url()})."
        ) from error
    try:
        for query in queries(change_set):
            for tool in SEARCH_TOOLS:
                try:
                    raw = await toolset.direct_call_tool(
                        tool, {"query": query, "as_of": as_of, "limit": per_query}
                    )
                except ModelRetry as error:  # the tool answered with an error, e.g. no embedding server
                    raise ToolServerUnavailable(
                        f"the tool server could not run {tool} ({error.message}); rag needs both searches"
                    ) from error
                result_lists.append(parse_hits(raw))
    finally:
        await toolset.__aexit__(None, None, None)
    return fuse(result_lists, limit)
