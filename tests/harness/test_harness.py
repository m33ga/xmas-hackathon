"""Harness mode end to end: the fake model over HTTP, the sample MCP server in process."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from pydantic_ai.mcp import MCPToolset

from coliziune.harness import run_review
from coliziune.harness.fake_model import start_in_thread
from coliziune.harness.output import Action
from coliziune.harness.prompts import tools_block
from coliziune.harness.session import ToolSession, versions_in
from tests.harness.sample_tools import server as sample_tools
from tests.harness.test_review import CHANGE_SET, entry

GOOD = "md/cp/art-324/alin-1@2009-04-14"
INVENTED = "md/cp/art-999/alin-1@2009-04-14"
PATHS = ["native", "structured"]


def review(tool_calling: str, script=None, tmp_path: Path | None = None, change_set=CHANGE_SET, budget=8):
    path = None
    if script is not None:
        assert tmp_path is not None
        path = tmp_path / "script.json"
        path.write_text(json.dumps(script, ensure_ascii=False), encoding="utf-8")
    model, url = start_in_thread(path)
    try:
        return run_review(
            change_set,
            entry(url, tool_calling),
            "harness",
            hardware="test",
            toolset=MCPToolset(sample_tools),
            tool_budget=budget,
        )
    finally:
        model.shutdown()


def finding(*citations: str) -> dict:
    return {
        "kind": "affected_provision",
        "severity": "medium",
        "title": "Efect asupra altor prevederi",
        "explanation": "Explicație.",
        "target": "md/cp/art-324/alin-1",
        "citations": list(citations),
    }


@pytest.mark.parametrize("tool_calling", PATHS)
def test_procedure_runs_checks_then_the_model(tool_calling):
    result = review(tool_calling)
    check, model = result.findings
    assert (check.source, check.kind, check.severity) == ("check", "category_change", "high")
    assert (model.source, model.citations) == ("model", [GOOD])
    # get_provision, run_checks and who_cites by the procedure, one get_provision by the model
    assert result.usage.tool_calls == 4
    assert result.grounding.model_dump() == {"retrieved": 3, "cited": 1, "rejected": 0, "dropped": 0}
    assert result.risk_score == 44


@pytest.mark.parametrize("tool_calling", PATHS)
def test_budget_caps_the_models_own_tool_calls(tool_calling, tmp_path):
    calls = [{"call": "search_text", "args": {"query": "corupere"}} for _ in range(3)]
    result = review(tool_calling, [*calls, {"findings": [], "affected": []}], tmp_path, budget=1)
    assert result.usage.tool_calls == 3 + 1


@pytest.mark.parametrize("tool_calling", PATHS)
def test_tools_outside_the_exploration_set_are_refused(tool_calling, tmp_path):
    script = [{"call": "run_checks", "args": {"change_set_id": "x"}}, {"findings": [], "affected": []}]
    assert review(tool_calling, script, tmp_path).usage.tool_calls == 3


@pytest.mark.parametrize("tool_calling", PATHS)
def test_search_results_become_citable(tool_calling, tmp_path):
    cited = "md/cp/art-326/alin-1@2009-04-14"
    script = [
        {"call": "search_text", "args": {"query": "traficul de influență"}},
        {"findings": [finding(cited)], "affected": ["md/cp/art-326/alin-1"]},
    ]
    result = review(tool_calling, script, tmp_path)
    assert result.findings[-1].citations == [cited]
    assert result.affected == ["md/cp/art-326/alin-1"]


@pytest.mark.parametrize("tool_calling", PATHS)
def test_guard_asks_once_to_fix_invented_citations(tool_calling, tmp_path):
    script = [{"findings": [finding(GOOD, INVENTED)]}, {"findings": [finding(GOOD)]}]
    result = review(tool_calling, script, tmp_path)
    assert result.findings[-1].citations == [GOOD]
    assert result.grounding.model_dump() == {"retrieved": 3, "cited": 2, "rejected": 1, "dropped": 0}


@pytest.mark.parametrize("tool_calling", PATHS)
def test_guard_drops_what_stays_ungrounded(tool_calling, tmp_path):
    result = review(tool_calling, [{"findings": [finding(INVENTED)]}], tmp_path)
    assert [f.source for f in result.findings] == ["check"]
    assert result.grounding.model_dump() == {"retrieved": 3, "cited": 1, "rejected": 1, "dropped": 1}


def test_a_change_set_the_tool_server_does_not_know_has_no_check_findings():
    unknown = CHANGE_SET.model_copy(update={"id": "manual-00000000-0000-4000-8000-000000000000"})
    result = review("native", change_set=unknown)
    assert [f.source for f in result.findings] == ["model"]


def test_versions_are_collected_from_any_shape():
    raw = {"a": [{"version": GOOD}, "text"], "b": {"c": INVENTED}, "d": "md/cp/art-1"}
    assert versions_in(raw) == {GOOD, INVENTED}
    assert versions_in(json.dumps(raw)) == set()


def test_tool_list_hides_as_of_and_marks_optional_arguments():
    schemas = {"who_cites": {"properties": {"id": {}, "as_of": {}, "limit": {}}, "required": ["id"]}}
    text = tools_block({"who_cites": "Provisions that cite the given one.\nMore."}, schemas)
    assert "- who_cites(id, limit?): Provisions that cite the given one." in text


def test_action_needs_what_its_kind_needs():
    with pytest.raises(ValidationError):
        Action(action="call")
    with pytest.raises(ValidationError):
        Action(action="finish")


@pytest.mark.parametrize("tool_calling", PATHS)
def test_a_version_id_passed_as_a_provision_id_reads_that_provision(tool_calling, tmp_path):
    cited = "md/cp/art-16/alin-3@2009-04-14"
    script = [{"call": "get_provision", "args": {"id": cited}}, {"findings": [finding(cited)]}]
    result = review(tool_calling, script, tmp_path)
    assert result.findings[-1].citations == [cited]
    assert result.grounding.rejected == 0


def test_exploration_tools_are_withdrawn_once_the_budget_is_spent():
    session = ToolSession(toolset=None, as_of="2026-12-19", budget=1)  # type: ignore[arg-type]
    session.schemas = {"get_provision": {}, "run_checks": {}}
    assert session.offered_tools == ["get_provision"]
    session.model_calls = 1
    assert session.offered_tools == []
