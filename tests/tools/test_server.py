import asyncio
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from fastmcp.client import Client
from fastmcp.client.transports import StdioTransport
from mcp.server.mcpserver import MCPServer
from pydantic_ai.exceptions import ModelRetry
from pydantic_ai.mcp import MCPToolset
from typer.testing import CliRunner

from coliziune.cli import app
from coliziune.contracts import (
    ActSummary,
    ArticleView,
    ChangeSet,
    CitingHit,
    DefinitionHit,
    HistoryEntry,
    ProvisionVersion,
    ProvisionView,
)
from coliziune.harness.retrieval import parse_hits, retrieve
from coliziune.tools.errors import SearchUnavailable
from coliziune.tools.server import build_server, fake_server
from coliziune.tools.store import FIXTURE_CORPUS, MemoryStore
from tests.tools.examples import BASE, ROOT, small_store

CORPUS = ROOT / FIXTURE_CORPUS
TOOLS = {
    "get_provision",
    "who_cites",
    "search_text",
    "search_semantic",
    "get_change_set",
    "apply_change_set",
    "run_checks",
    "get_article",
    "get_history",
    "get_definitions",
    "list_acts",
}
PENALTY_CUT = ROOT / "tests" / "fixtures" / "changesets" / "manual-cp-326-penalty-cut.json"


@pytest.fixture(scope="module")
def server() -> MCPServer:
    return fake_server(CORPUS)


def call(client: Any, tool: str, arguments: dict[str, Any]) -> Any:
    """Call one tool the way the harness does: through a pydantic-ai MCP toolset."""

    async def run() -> Any:
        async with MCPToolset(client) as toolset:
            return await toolset.direct_call_tool(tool, arguments)

    return asyncio.run(run())


def tool_names(client: Any) -> set[str]:
    async def run() -> set[str]:
        async with Client(client) as connected:
            return {tool.name for tool in await connected.list_tools()}

    return asyncio.run(run())


def test_server_lists_the_tools(server: MCPServer):
    assert tool_names(server) == TOOLS


def test_get_provision_over_mcp(server: MCPServer):
    raw = call(server, "get_provision", {"id": "md/cp/art-16/alin-4", "as_of": "2026-12-19"})

    view = ProvisionView.model_validate(raw)
    assert view.version == "md/cp/art-16/alin-4@2009-04-14"
    assert view.heading == "Clasificarea infracțiunilor"


def test_who_cites_over_mcp(server: MCPServer):
    raw = call(server, "who_cites", {"id": "md/cp/art-60/alin-1"})

    hits = [CitingHit.model_validate(item) for item in raw]
    assert [h.from_id for h in hits] == ["md/cp/art-60/alin-4", "md/cp/art-95/alin-4"]


def test_search_text_results_parse_like_the_harness_reads_them(server: MCPServer):
    raw = call(server, "search_text", {"query": "trafic de influență", "as_of": "2026-12-19", "limit": 3})

    hits = parse_hits(raw)
    assert hits[0].id == "md/cp/art-326"
    assert len(hits) == 3


def test_search_semantic_over_mcp(server: MCPServer):
    raw = call(server, "search_semantic", {"query": "persoana bolnava psihic", "limit": 2})

    hits = parse_hits(raw)
    assert len(hits) == 2
    assert hits[0].id.startswith("md/cp/art-95")


def test_harness_rag_retrieval_runs_on_the_fake(server: MCPServer):
    change_set = ChangeSet.model_validate_json(PENALTY_CUT.read_text(encoding="utf-8"))

    hits = asyncio.run(retrieve(MCPToolset(server), change_set, limit=3))

    assert hits[0].id.startswith("md/cp/art-326")
    assert all(hit.version.endswith("@2009-04-14") for hit in hits)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        pytest.param({"id": "md/cp/art-999"}, "no provision md/cp/art-999 in the corpus", id="unknown"),
        pytest.param({"id": "art. 16"}, "malformed provision id", id="malformed"),
        pytest.param({"id": "md/cp/art-16", "max_chars": 0}, "max_chars must be at least 1", id="bad-max"),
    ],
)
def test_errors_reach_the_model_with_their_message(server: MCPServer, arguments: dict, message: str):
    with pytest.raises(ModelRetry, match=message):
        call(server, "get_provision", arguments)


def test_bad_corpus_data_is_a_server_crash_not_a_caller_error():
    pid = "md/cp/art-16"
    broken = ProvisionVersion.model_construct(
        provision_id=pid,
        valid_from=BASE,
        valid_to=None,
        text="...",
        amended_by="not an act",
        content_hash="h",
    )
    server = build_server(small_store(broken))

    with pytest.raises(ModelRetry) as error:
        call(server, "get_provision", {"id": pid})

    assert "validation error" not in str(error.value)


def test_change_set_tools_over_mcp(server: MCPServer):
    change_set = ChangeSet.model_validate_json(PENALTY_CUT.read_text(encoding="utf-8"))

    raw = call(server, "get_change_set", {"id": change_set.id})
    applied = call(server, "apply_change_set", {"id": change_set.id, "provision_id": "md/cp/art-326/alin-1"})
    findings = call(server, "run_checks", {"change_set_id": change_set.id})

    assert ChangeSet.model_validate(raw) == change_set
    assert applied["after"].endswith("până la 5 ani.")
    # 3 to 5 years keeps the 2009 category; the new wording drops "intenționat" and "în scopul"
    assert [finding["kind"] for finding in findings] == ["removed_safeguard"]


def test_unknown_change_set_reaches_the_model(server: MCPServer):
    with pytest.raises(ModelRetry, match="no change set manual-x"):
        call(server, "run_checks", {"change_set_id": "manual-x"})


def test_lookup_tools_over_mcp(server: MCPServer):
    article = call(server, "get_article", {"act": "cp", "article": "16"})
    history = call(server, "get_history", {"id": "md/cp/art-16/alin-2"})
    defined = call(server, "get_definitions", {"term": "infracțiuni ușoare"})
    acts = call(server, "list_acts", {})

    assert ArticleView.model_validate(article).children[1].id == "md/cp/art-16/alin-2"
    assert [HistoryEntry.model_validate(e).version for e in history] == ["md/cp/art-16/alin-2@2009-04-14"]
    assert [DefinitionHit.model_validate(d).id for d in defined] == ["md/cp/art-16/alin-2"]
    assert [ActSummary.model_validate(a).id for a in acts] == ["cp"]


class NoEmbeddingsStore(MemoryStore):
    def search_semantic(self, query: str, as_of: Any, act: Any, limit: int) -> Any:
        raise SearchUnavailable("semantic search unavailable: embedding server unreachable")


def test_unavailable_search_reaches_the_model_with_its_reason():
    store = NoEmbeddingsStore(acts={}, provisions={}, versions={}, references=[])

    with pytest.raises(ModelRetry, match="embedding server unreachable"):
        call(build_server(store), "search_semantic", {"query": "prescripție"})


def test_cli_serves_the_fake_over_stdio_from_any_folder(tmp_path: Path):
    # MCP clients start the server from their own working folder
    cli = ["-c", "from coliziune.cli import app; app()"]
    transport = StdioTransport(
        command=sys.executable, args=[*cli, "tools", "serve", "--fake"], cwd=str(tmp_path)
    )

    raw = call(Client(transport), "get_provision", {"id": "md/cp/art-60/alin-1/lit-c"})

    assert ProvisionView.model_validate(raw).text == "c) 15 ani de la săvîrșirea unei infracțiuni grave;"


def test_cli_without_postgres_says_how_to_start_it(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody:x@127.0.0.1:1/none?connect_timeout=2")

    result = CliRunner().invoke(app, ["tools", "serve"])

    assert result.exit_code == 1
    assert "cannot reach Postgres" in result.stderr
    assert "docker compose up" in result.stderr


@pytest.mark.integration
def test_cli_serves_the_postgres_tools_over_stdio(tmp_path: Path):
    cli = ["-c", "from coliziune.cli import app; app()"]
    # MCP stdio clients pass only a minimal environment: hand over DATABASE_URL (the test database)
    transport = StdioTransport(
        command=sys.executable,
        args=[*cli, "tools", "serve"],
        cwd=str(tmp_path),
        env={"DATABASE_URL": os.environ["DATABASE_URL"]},
    )

    async def run() -> tuple[str, set[str]]:
        async with Client(transport) as client:
            info = client.server_info.name if client.server_info else ""
            return info, {tool.name for tool in await client.list_tools()}

    name, tools = asyncio.run(run())

    assert name == "coliziune-tools"  # the fake one is "coliziune-tools-fake"
    assert tools == TOOLS


def test_cli_reports_a_missing_corpus(tmp_path: Path):
    result = CliRunner().invoke(app, ["tools", "serve", "--fake", "--corpus", str(tmp_path / "none.sql")])

    assert result.exit_code == 1
    assert "no corpus fixture at" in result.stderr
