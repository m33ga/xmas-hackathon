import asyncio
import json
from pathlib import Path

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic_ai.mcp import MCPToolset

from coliziune.contracts import ChangeSet, SearchHit
from coliziune.harness.errors import ToolServerUnavailable
from coliziune.harness.prompts import change_set_prompt
from coliziune.harness.retrieval import fuse, parse_hits, queries, retrieve
from tests.harness.sample_tools import server

HERE = Path(__file__).parent
CHANGE_SET = ChangeSet.model_validate_json((HERE / "change_set.json").read_text(encoding="utf-8"))


def hit(pid: str, score: float = 1.0) -> SearchHit:
    return SearchHit(id=pid, version=f"{pid}@2009-04-14", heading=None, snippet="text", score=score)


def test_queries_name_the_provision_and_the_new_words():
    [query] = queries(CHANGE_SET)
    assert query.startswith("art. 324 alin. (1) Codul penal")
    assert "persoană publică" in query


def test_fuse_rewards_hits_found_by_both_searches():
    a, b, c = hit("md/cp/art-16/alin-3"), hit("md/cp/art-60/alin-1"), hit("md/cp/art-324/alin-1")
    fused = fuse([[a, b], [c, b]], limit=2)
    assert [h.id for h in fused] == ["md/cp/art-60/alin-1", "md/cp/art-16/alin-3"]
    assert fused[0].score > fused[1].score


@pytest.mark.parametrize(
    "raw",
    [
        [hit("md/cp/art-16/alin-3").model_dump()],
        {"result": [hit("md/cp/art-16/alin-3").model_dump()]},
        json.dumps([hit("md/cp/art-16/alin-3").model_dump()]),
    ],
)
def test_parse_hits_accepts_each_result_shape(raw):
    assert [h.id for h in parse_hits(raw)] == ["md/cp/art-16/alin-3"]


@pytest.mark.parametrize("client", [server, HERE / "sample_tools.py"], ids=["in-process", "stdio"])
def test_retrieve_over_mcp(client):
    hits = asyncio.run(retrieve(MCPToolset(client), CHANGE_SET, limit=3))
    assert len(hits) == 3
    assert hits[0].id == "md/cp/art-324/alin-1"
    assert len({h.version for h in hits}) == 3


def test_prompt_lists_context_with_version_ids_to_cite():
    hits = asyncio.run(retrieve(MCPToolset(server), CHANGE_SET, limit=2))
    prompt = change_set_prompt(CHANGE_SET, hits)
    assert "[md/cp/art-324/alin-1@2009-04-14] art. 324 alin. (1) Codul penal Coruperea pasivă:" in prompt


def test_retrieve_reports_a_search_tool_that_fails():
    """A search tool that answers with an error (e.g. no embedding server) ends the review as a service
    to start, with the tool's reason, instead of crashing with a traceback."""
    failing = MCPServer("failing-search")

    @failing.tool()
    def search_text(query: str, as_of: str | None = None, act: str | None = None, limit: int = 10) -> list:
        return []

    @failing.tool()
    def search_semantic(
        query: str, as_of: str | None = None, act: str | None = None, limit: int = 10
    ) -> list:
        raise ToolError("semantic search unavailable: embedding server unreachable")

    with pytest.raises(ToolServerUnavailable, match=r"search_semantic.*embedding server unreachable"):
        asyncio.run(retrieve(MCPToolset(failing), CHANGE_SET))
