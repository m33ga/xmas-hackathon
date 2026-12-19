import json
from pathlib import Path

import pytest
from pydantic_ai.mcp import MCPToolset

from coliziune.contracts import ChangeSet, ModelEntry, ReviewResult
from coliziune.harness import run_review
from coliziune.harness.errors import ModelUnavailable, NotReviewable, ToolServerUnavailable
from coliziune.harness.fake_model import start_in_thread
from coliziune.harness.prompts import change_set_prompt, citation
from tests.harness.sample_tools import server as sample_tools

HERE = Path(__file__).parent
CHANGE_SET = ChangeSet.model_validate_json((HERE / "change_set.json").read_text(encoding="utf-8"))


@pytest.fixture
def fake_endpoint():
    server, url = start_in_thread()
    yield url
    server.shutdown()


def entry(url: str, tool_calling: str) -> ModelEntry:
    return ModelEntry(
        id=f"fake-{tool_calling}",
        endpoint=url,
        model="coliziune-fake",
        tool_calling=tool_calling,
        context=32768,
        temperature=0.1,
    )


@pytest.mark.parametrize("tool_calling", ["native", "structured"])
def test_bare_review_end_to_end_over_http(fake_endpoint, tool_calling):
    result = run_review(CHANGE_SET, entry(fake_endpoint, tool_calling), "bare", hardware="test")
    assert isinstance(result, ReviewResult)
    assert result.mode == "bare"
    assert result.change_set_id == CHANGE_SET.id
    assert [f.target for f in result.findings] == ["md/cp/art-324/alin-1"]
    assert result.risk_score == 14
    assert result.usage.tokens_in > 0
    ReviewResult.model_validate_json(result.model_dump_json())


def test_scripted_answer(tmp_path):
    script = tmp_path / "answer.json"
    script.write_text(json.dumps({"findings": [], "affected": ["md/cp/art-16/alin-3"]}), encoding="utf-8")
    server, url = start_in_thread(script)
    try:
        result = run_review(CHANGE_SET, entry(url, "native"), "bare", hardware="test")
    finally:
        server.shutdown()
    assert result.findings == []
    assert result.affected == ["md/cp/art-16/alin-3"]
    assert result.risk_score == 6


def test_rag_review_pastes_retrieved_provisions_and_counts_them(tmp_path):
    cited = "md/cp/art-16/alin-3@2009-04-14"
    answer = {
        "findings": [
            {
                "kind": "category_change",
                "severity": "high",
                "title": "Categoria infracțiunii se schimbă",
                "explanation": "Pedeapsa maximă de 5 ani face fapta mai puțin gravă.",
                "target": "md/cp/art-324/alin-1",
                "citations": [cited, "md/cp/art-999@2009-04-14"],
            }
        ],
        "affected": ["md/cp/art-16/alin-3"],
    }
    script = tmp_path / "answer.json"
    script.write_text(json.dumps(answer, ensure_ascii=False), encoding="utf-8")
    model, url = start_in_thread(script)
    try:
        result = run_review(
            CHANGE_SET, entry(url, "native"), "rag", hardware="test", toolset=MCPToolset(sample_tools)
        )
    finally:
        model.shutdown()
    assert result.mode == "rag"
    assert result.grounding.retrieved == 6
    assert result.grounding.cited == 2
    assert result.findings[0].citations == [cited, "md/cp/art-999@2009-04-14"]
    assert result.usage.tool_calls == 2
    assert result.risk_score == 36


def test_modes_not_built_yet_are_refused(fake_endpoint):
    with pytest.raises(NotImplementedError):
        run_review(CHANGE_SET, entry(fake_endpoint, "native"), "harness", hardware="test")


def test_change_set_without_ops_is_refused(fake_endpoint):
    empty = CHANGE_SET.model_copy(update={"ops": [], "status": "not_reviewable"})
    with pytest.raises(NotReviewable):
        run_review(empty, entry(fake_endpoint, "native"), "bare", hardware="test")


def test_prompt_describes_operations_in_human_terms():
    prompt = change_set_prompt(CHANGE_SET)
    assert "md/cp/art-324/alin-1 (art. 324 alin. (1) Codul penal): replaced by" in prompt
    assert "2026-12-19" in prompt
    assert citation("md/cp/art-106-1/alin-2") == "art. 106^1 alin. (2) Codul penal"


def test_review_fixture_is_valid():
    fixture = HERE.parent / "fixtures" / "reviews" / "bare.json"
    ReviewResult.model_validate_json(fixture.read_text(encoding="utf-8"))


def _free_port() -> int:
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_model_server_down_is_reported_plainly():
    down = entry(f"http://127.0.0.1:{_free_port()}/v1", "native")
    with pytest.raises(ModelUnavailable, match="Is the model server running"):
        run_review(CHANGE_SET, down, "bare", hardware="test")


def test_tool_server_down_is_reported_plainly(fake_endpoint):
    toolset = MCPToolset(f"http://127.0.0.1:{_free_port()}/mcp")
    with pytest.raises(ToolServerUnavailable, match="TOOLS_URL"):
        run_review(CHANGE_SET, entry(fake_endpoint, "native"), "rag", hardware="test", toolset=toolset)
