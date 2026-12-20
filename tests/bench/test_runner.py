import asyncio
import json
from pathlib import Path

import pytest
from pydantic_ai.mcp import MCPToolset

from coliziune.bench.golden import load_golden
from coliziune.bench.report import by_source, load, render
from coliziune.bench.runner import (
    META,
    RESULTS,
    CorpusToolServer,
    RunMismatch,
    RunPlan,
    read_checks,
    read_results,
    run,
    served_change_sets,
)
from coliziune.contracts import ModelEntry
from coliziune.harness.fake_model import start_in_thread
from coliziune.tools.server import fake_server

SMOKE = Path("bench/golden/smoke.jsonl")
FIXTURE_CORPUS = Path("tests/fixtures/corpus/cp-sample.sql")


@pytest.fixture
def fake_model():
    server, url = start_in_thread()
    yield url
    server.shutdown()


def entry(url: str, name: str = "fake-structured") -> ModelEntry:
    return ModelEntry(
        id=name,
        endpoint=url,
        model="coliziune-fake",
        tool_calling="structured",
        context=32768,
        temperature=0.1,
    )


def plan(tmp_path: Path, models: list[ModelEntry], modes=("bare", "rag", "harness")) -> RunPlan:
    return RunPlan(
        run_dir=tmp_path / "run",
        golden=SMOKE,
        models=models,
        modes=list(modes),
        split="all",
        corpus=FIXTURE_CORPUS,
        hardware="test machine",
    )


def toolset() -> MCPToolset:
    return MCPToolset(fake_server(FIXTURE_CORPUS, benchmark=SMOKE))


def go(p: RunPlan):
    return asyncio.run(run(p, toolset, progress=lambda _: None))


def test_runs_every_case_model_and_mode_and_scores_them(tmp_path, fake_model):
    summary = go(plan(tmp_path, [entry(fake_model)]))
    cases = load_golden(SMOKE)
    lines = read_results(tmp_path / "run")
    assert summary.done == len(cases) * 3 == len(lines)
    assert {(line.case_id, line.mode) for line in lines} == {
        (c.id, m) for c in cases for m in ("bare", "rag", "harness")
    }
    meta = json.loads((tmp_path / "run" / META).read_text(encoding="utf-8"))
    assert meta["split"] == "all"
    assert meta["models"][0]["id"] == "fake-structured"
    assert all(line.git_commit for line in read_results(tmp_path / "run"))
    assert len(meta["golden_sha256"]) == 64
    # The scripted model reports one affected_provision finding: never a scored kind, so without the rule
    # checks (bare, rag) no true or false positives, and every expected finding is missed.
    for line in lines:
        case = next(c for c in cases if c.id == line.case_id)
        assert line.result is not None
        if line.mode != "harness":
            assert line.scores.true_positives == line.scores.false_positives == 0
            assert line.scores.false_negatives == len(case.expected.findings)
    harness = [line for line in lines if line.mode == "harness"]
    # In harness mode it cites a version it looked up: real, so nothing invalid is delivered.
    assert all(line.scores.delivered_invalid == 0 for line in harness)
    assert any(line.scores.delivered_citations for line in harness)


def test_a_run_resumes_where_it_stopped(tmp_path, fake_model):
    p = plan(tmp_path, [entry(fake_model)], modes=("bare",))
    go(p)
    results = tmp_path / "run" / RESULTS
    kept = results.read_text(encoding="utf-8").splitlines()[:2]
    results.write_text("\n".join(kept) + "\n", encoding="utf-8")
    summary = go(p)
    assert summary.skipped == 2
    assert summary.done == len(load_golden(SMOKE)) - 2
    assert len(read_results(tmp_path / "run")) == len(load_golden(SMOKE))


def test_a_run_adds_modes_and_models_later(tmp_path, fake_model):
    go(plan(tmp_path, [entry(fake_model)], modes=("bare",)))
    summary = go(plan(tmp_path, [entry(fake_model), entry(fake_model, "fake-b")], modes=("bare", "rag")))
    cases = len(load_golden(SMOKE))
    assert summary.skipped == cases
    assert summary.done == 3 * cases
    meta = json.loads((tmp_path / "run" / META).read_text(encoding="utf-8"))
    assert [m["id"] for m in meta["models"]] == ["fake-structured", "fake-b"]
    assert meta["modes"] == ["bare", "rag"]


def test_a_resumed_run_must_be_the_same_run(tmp_path, fake_model):
    p = plan(tmp_path, [entry(fake_model)], modes=("bare",))
    go(p)
    p.split = "test"
    with pytest.raises(RunMismatch, match="split"):
        go(p)


def test_a_failed_review_is_scored_not_dropped(tmp_path):
    script = tmp_path / "never-valid.json"
    script.write_text(json.dumps({"findings": "none"}), encoding="utf-8")
    server, url = start_in_thread(script)
    try:
        go(plan(tmp_path, [entry(url)], modes=("bare",)))
    finally:
        server.shutdown()
    lines = read_results(tmp_path / "run")
    assert lines and all(line.result is None and line.error for line in lines)
    assert sum(line.scores.false_negatives for line in lines) == sum(
        len(c.expected.findings) for c in load_golden(SMOKE)
    )


def test_report_is_generated_from_stored_runs(tmp_path, fake_model):
    go(plan(tmp_path, [entry(fake_model), entry(fake_model, "fake-b")]))
    report = load([tmp_path / "run"])
    text = render(report, tmp_path / "charts", "charts")
    assert "| `fake-structured` | harness |" in text
    assert "## Switching the model" in text
    assert "default: fake-b" in text
    assert "| C1 |" in text and "| C6 |" in text
    for chart in ("f1-by-mode.svg", "invalid-citations-by-mode.svg", "false-alarms-by-mode.svg"):
        svg = (tmp_path / "charts" / chart).read_text(encoding="utf-8")
        assert svg.startswith("<svg") and "fake-b" in svg
    assert "—" not in text
    # Same stored runs, same report.
    assert render(load([tmp_path / "run"]), tmp_path / "charts", "charts") == text


def test_the_harness_runs_the_rule_checks_on_the_case_change_sets(tmp_path, fake_model):
    p = plan(tmp_path, [entry(fake_model)], modes=("bare", "harness"))
    go(p)
    lines = read_results(tmp_path / "run")
    # The scripted model finds nothing scored; the rule checks do, in harness mode only.
    assert sum(line.scores.true_positives for line in lines if line.mode == "bare") == 0
    assert sum(line.scores.true_positives for line in lines if line.mode == "harness") > 0
    # The rule check findings are recorded per case, apart from the merged review.
    checks = read_checks(tmp_path / "run")
    assert set(checks) == {line.case_id for line in lines}
    assert any(checks.values())
    report = load([tmp_path / "run"])
    harness = report.cells[("fake-structured", "harness")]
    alone = by_source(harness, report.cases, "check", report.checks)
    assert sum(line.scores.true_positives for line in alone.lines) == sum(
        line.scores.true_positives for line in harness.lines
    )
    text = render(report, tmp_path / "charts", "charts")
    assert "| `fake-structured` | rule checks alone |" in text
    assert "| `fake-structured` | what the model adds | 0.00 " in text


def test_a_run_refuses_a_tool_server_without_the_case_change_sets(tmp_path, fake_model):
    without = lambda: MCPToolset(fake_server(FIXTURE_CORPUS))  # noqa: E731
    with pytest.raises(RunMismatch, match="serves 0 of 5"):
        asyncio.run(run(plan(tmp_path, [entry(fake_model)], modes=("rag",)), without, progress=print))
    # Bare mode needs no tool server.
    asyncio.run(run(plan(tmp_path, [entry(fake_model)], modes=("bare",)), without, progress=print))


def test_the_corpus_tool_server_serves_the_case_change_sets():
    change_sets = [case.change_set for case in load_golden(SMOKE)]
    with CorpusToolServer(FIXTURE_CORPUS, SMOKE) as server:
        served = asyncio.run(served_change_sets(lambda: MCPToolset(server.url), change_sets))
    assert served == len(change_sets)


def test_a_failed_review_still_holds_the_rule_check_findings_of_its_case():
    from coliziune.bench.golden import load_golden
    from coliziune.bench.report import Cell, by_source
    from coliziune.bench.scoring import score
    from coliziune.contracts import Finding, RunResultLine

    case = next(c for c in load_golden(SMOKE) if c.expected.findings)
    expected = case.expected.findings[0]
    found = Finding(
        kind=expected.kind,
        severity="high",
        title="t",
        explanation="e",
        target=expected.target,
        citations=[],
        source="check",
    )
    failed = RunResultLine(
        case_id=case.id, model="m", mode="harness", result=None, error="x", scores=score(case, None)
    )
    alone = by_source(Cell("m", "harness", [failed]), {case.id: case}, "check", {case.id: [found]})
    assert alone.lines[0].scores.true_positives == 1
