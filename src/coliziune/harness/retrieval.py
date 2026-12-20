"""Retrieval for rag mode: the harness, not the model, calls the MCP tools and builds the context.

Rag mode uses the same tools the model gets in harness mode, so the two modes differ only in who decides
what to look up. The harness reaches tools through MCP only, never by importing `coliziune.tools`.

The context of a rag review (`rag_context`) is, as of the change set's base date:
- the text in force of each changed provision (or of the unit an inserted one goes into);
- each article the new texts cite, so a citation of a repealed article shows up with its empty version;
- the top chunks of both searches, fused, for one query per operation;
- when new text sets a sanction, the top semantic chunks for each query about what a sanction decides
  (offence category, limitation period). These queries name a concept rather than words of the change,
  so full-text search adds only noise to them.
Every item carries the version id to cite; the grounding guard accepts only those.
"""

import os
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from typing import Any

from dotenv import load_dotenv
from pydantic_ai.exceptions import ModelRetry
from pydantic_ai.mcp import MCPError, MCPToolset

from coliziune.amendments.units import UNIT_REF_RE, find_unit_refs
from coliziune.contracts import AmendmentOp, ChangeSet, ProvisionId, SearchHit
from coliziune.harness.errors import ToolServerUnavailable
from coliziune.harness.prompts import citation
from coliziune.harness.results import as_list

DEFAULT_TOOLS_URL = "http://127.0.0.1:8765/mcp"
SEARCH_TOOLS = ("search_text", "search_semantic")
RRF_K = 60
"""Reciprocal rank fusion constant: score = sum over result lists of 1 / (RRF_K + rank)."""

MAX_QUERY_CHARS = 600
CONTEXT_CHARS = 1200
"""Text of a changed or cited provision pasted into a rag prompt is cut to this length."""

SANCTION_WORDS = ("se pedepse", "pedeapsa", "închisoare", "inchisoare")
EFFECT_QUERIES = (
    "clasificarea infracțiunilor în funcție de pedeapsa maximă cu închisoare prevăzută de lege",
    "termenele de prescripție a tragerii la răspundere penală după categoria infracțiunii",
)
"""What a change of sanction decides besides the penalty itself: the offence category and the limitation
period. Asked whenever new text sets a sanction, whatever the act."""
EFFECT_LIMIT = 5
"""Semantic chunks kept for each effect query."""


def tools_url() -> str:
    load_dotenv()
    return os.environ.get("TOOLS_URL", DEFAULT_TOOLS_URL)


def default_toolset() -> MCPToolset:
    return MCPToolset(tools_url())


def queries(change_set: ChangeSet) -> list[str]:
    """One query per operation: where it applies, and the words it adds or removes."""
    return [_query(op) for op in change_set.ops]


def effect_queries(change_set: ChangeSet) -> list[str]:
    """The sanction queries, when some new text in the change set sets a sanction."""
    texts = " ".join((op.text or "").lower() for op in change_set.ops)
    return list(EFFECT_QUERIES) if any(word in texts for word in SANCTION_WORDS) else []


def cited_articles(change_set: ChangeSet) -> list[str]:
    """Articles of the changed acts that the new texts cite, other than the changed articles themselves."""
    changed = {_article(op.target) for op in change_set.ops}
    found: list[str] = []
    for op in change_set.ops:
        act = ProvisionId.parse(op.target).act
        for match in UNIT_REF_RE.finditer(op.text or ""):
            try:
                refs = find_unit_refs(match.group(0))
            except ValueError:
                continue
            for ref in refs:
                if ref.kind == "art":
                    found += [f"md/{act}/art-{value}" for value in ref.values]
    return [article for article in dict.fromkeys(found) if article not in changed]


def _article(provision: str) -> str:
    pid = ProvisionId.parse(provision)
    return str(ProvisionId(pid.act, pid.units[:1]))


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
    async with _entered(toolset):
        hits, _ = await _search(toolset, change_set, queries(change_set), limit, per_query)
    return hits


async def rag_context(
    toolset: MCPToolset, change_set: ChangeSet, limit: int = 8, per_query: int = 10
) -> tuple[list[SearchHit], int]:
    """The whole rag context (see the module docstring), without repeats, and the tool calls it took."""
    async with _entered(toolset):
        anchors, calls = await _provisions(toolset, change_set, _anchors(change_set))
        cited, cited_calls = await _provisions(toolset, change_set, cited_articles(change_set))
        hits, search_calls = await _search(toolset, change_set, queries(change_set), limit, per_query)
        effects: list[SearchHit] = []
        for query in effect_queries(change_set):
            found, _ = await _search(
                toolset, change_set, [query], EFFECT_LIMIT, EFFECT_LIMIT, ("search_semantic",)
            )
            effects += found
            search_calls += 1
    context: dict[str, SearchHit] = {}
    for hit in [*anchors, *cited, *hits, *effects]:
        context.setdefault(hit.version, hit)
    return list(context.values()), calls + cited_calls + search_calls


def _anchors(change_set: ChangeSet) -> list[str]:
    """Each changed provision; for an insert, the unit it goes into as well, since the new one has no text."""
    ids: list[str] = []
    for op in change_set.ops:
        ids.append(op.target)
        parent = ProvisionId.parse(op.target).parent
        if op.op == "insert" and parent is not None:
            ids.append(str(parent))
    return list(dict.fromkeys(ids))


async def _provisions(
    toolset: MCPToolset, change_set: ChangeSet, ids: list[str]
) -> tuple[list[SearchHit], int]:
    """`get_provision` of each id as of the base date; one the corpus does not have is left out."""
    as_of = change_set.base_date.isoformat()
    found: list[SearchHit] = []
    for pid in ids:
        try:
            view = await toolset.direct_call_tool("get_provision", {"id": pid, "as_of": as_of})
        except (ModelRetry, MCPError):  # not in the corpus, or not in force on the base date
            continue
        if isinstance(view, dict) and isinstance(view.get("version"), str):
            text = (view.get("text") or "")[:CONTEXT_CHARS]
            found.append(
                SearchHit(
                    id=pid, version=view["version"], heading=view.get("heading"), snippet=text, score=0.0
                )
            )
    return found, len(ids)


async def _search(
    toolset: MCPToolset,
    change_set: ChangeSet,
    searched: list[str],
    limit: int,
    per_query: int,
    tools: tuple[str, ...] = SEARCH_TOOLS,
) -> tuple[list[SearchHit], int]:
    as_of = change_set.base_date.isoformat()
    result_lists: list[list[SearchHit]] = []
    for query in dict.fromkeys(searched):
        for tool in tools:
            try:
                raw = await toolset.direct_call_tool(
                    tool, {"query": query, "as_of": as_of, "limit": per_query}
                )
            except ModelRetry as error:  # the tool answered with an error, e.g. no embedding server
                raise ToolServerUnavailable(
                    f"the tool server could not run {tool} ({error.message}); rag needs both searches"
                ) from error
            result_lists.append(parse_hits(raw))
    return fuse(result_lists, limit), len(result_lists)


@asynccontextmanager
async def _entered(toolset: MCPToolset) -> AsyncIterator[None]:
    try:
        await toolset.__aenter__()
    except (RuntimeError, OSError) as error:
        raise ToolServerUnavailable(
            f"cannot reach the MCP tool server ({error}). Start it, or set TOOLS_URL (now {tools_url()})."
        ) from error
    try:
        yield
    finally:
        await toolset.__aexit__(None, None, None)
