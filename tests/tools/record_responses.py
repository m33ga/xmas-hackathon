"""Record what the fake tool server answers for each change set fixture, into tests/fixtures/tools/.

For every change set in tests/fixtures/changesets/ it calls, over MCP and as of the change set's base date:
`get_provision` and `who_cites` on each target (and `get_provision` on the unit an insert goes into),
then `search_text` and `search_semantic` with the queries the harness builds in rag mode, then
`apply_change_set` on each target and `run_checks`. Errors are
recorded with their message. Run it again after changing the tools or the corpus fixture:

    uv run python -m tests.tools.record_responses

`tests/tools/test_recorded_responses.py` fails while a recording is out of date.
"""

import asyncio
import json
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from pydantic_ai.exceptions import ModelRetry
from pydantic_ai.mcp import MCPToolset

from coliziune.contracts import ChangeSet, ProvisionId
from coliziune.harness.retrieval import effect_queries, queries
from coliziune.tools.server import fake_server
from coliziune.tools.store import FIXTURE_CORPUS

ROOT = Path(__file__).parents[2]
CHANGE_SETS = ROOT / "tests" / "fixtures" / "changesets"
RECORDINGS = ROOT / "tests" / "fixtures" / "tools"
SEARCH_LIMIT = 5
SEARCH_TOOLS = ("search_text", "search_semantic")

Call = tuple[str, dict[str, Any]]


def planned_calls(change_set: ChangeSet) -> list[Call]:
    """The tool calls to record for one change set, in a fixed order, without repeats."""
    as_of = change_set.base_date.isoformat()
    targets = list(dict.fromkeys(op.target for op in change_set.ops))
    ids: list[str] = []
    for op in change_set.ops:
        ids.append(op.target)
        parent = ProvisionId.parse(op.target).parent
        if op.op == "insert" and parent is not None:
            ids.append(str(parent))
    unique_ids = list(dict.fromkeys(ids))
    calls: list[Call] = [("get_provision", {"id": pid, "as_of": as_of}) for pid in unique_ids]
    calls += [("who_cites", {"id": target, "as_of": as_of}) for target in targets]
    for query in dict.fromkeys(queries(change_set) + effect_queries(change_set)):
        calls += [(tool, {"query": query, "as_of": as_of, "limit": SEARCH_LIMIT}) for tool in SEARCH_TOOLS]
    calls += [("apply_change_set", {"id": change_set.id, "provision_id": target}) for target in targets]
    calls.append(("run_checks", {"change_set_id": change_set.id}))
    return calls


async def record(change_set: ChangeSet, server: MCPServer) -> dict[str, Any]:
    """The answers of `server` to the planned calls, as one JSON-ready recording."""
    entries: list[dict[str, Any]] = []
    async with MCPToolset(server) as toolset:
        for tool, arguments in planned_calls(change_set):
            entry: dict[str, Any] = {"tool": tool, "arguments": arguments}
            try:
                entry["result"] = await toolset.direct_call_tool(tool, arguments)
            except ModelRetry as error:
                entry["error"] = str(error)
            entries.append(entry)
    return {
        "change_set": change_set.id,
        "revision": change_set.revision,
        "corpus": FIXTURE_CORPUS.as_posix(),
        "calls": entries,
    }


def recordings() -> dict[Path, str]:
    """Recording file -> its JSON text, for every change set fixture."""
    server = fake_server(ROOT / FIXTURE_CORPUS)
    texts = {}
    for path in sorted(CHANGE_SETS.glob("*.json")):
        change_set = ChangeSet.model_validate_json(path.read_text(encoding="utf-8"))
        recording = asyncio.run(record(change_set, server))
        texts[RECORDINGS / path.name] = json.dumps(recording, ensure_ascii=False, indent=2) + "\n"
    return texts


def main() -> None:
    for path, text in recordings().items():
        path.write_text(text, encoding="utf-8", newline="\n")
        print(path.relative_to(ROOT).as_posix())


if __name__ == "__main__":
    main()
