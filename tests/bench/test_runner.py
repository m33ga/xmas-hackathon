from pathlib import Path

import pytest

from coliziune.bench.report import report
from coliziune.bench.runner import case_split, execute_matrix, read_cases, trial_records
from coliziune.contracts import ReviewResult, load_registry
from coliziune.harness.errors import ModelUnavailable, ReviewFailed
from coliziune.tools.store import load_benchmark_change_sets

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "bench/golden/smoke.jsonl"


def test_overlay_matches_exact_inputs():
    changes = load_benchmark_change_sets(GOLDEN)
    cases = read_cases(GOLDEN, "smoke")
    assert len(changes) == 5
    assert all(changes[case.change_set.id] == [case.change_set] for case in cases)
    assert {case_split(str(i)) for i in range(100)} == {"dev", "test"}
    with pytest.raises(ValueError, match="development-only"):
        read_cases(GOLDEN, "test")


def test_resume_and_failures(tmp_path):
    registry = load_registry(ROOT / "config/models.yaml")
    fixture = ReviewResult.model_validate_json((ROOT / "tests/fixtures/reviews/bare.json").read_text())
    calls = []

    def result(change_set, entry, mode, **kwargs):
        calls.append(change_set.id)
        if len(calls) == 2:
            raise ReviewFailed("invalid output")
        if len(calls) == 3:
            raise ModelUnavailable("offline")
        return fixture.model_copy(update={"change_set_id": change_set.id, "model": entry.id, "mode": mode})

    args = (tmp_path, GOLDEN, registry, ["fake-structured"], ["bare"], "smoke", 2, "fixture-test")
    with pytest.raises(ModelUnavailable):
        execute_matrix(*args, reviewer=result, check_tools=False)
    assert len(trial_records(tmp_path)) == 2
    stats = execute_matrix(*args, reviewer=result, check_tools=False)
    assert stats == {"planned": 10, "completed": 10, "model_failures": 1}
    assert len(calls) == 11
    assert len((tmp_path / "results.jsonl").read_text().splitlines()) == 9
    assert len((tmp_path / "failures.jsonl").read_text().splitlines()) == 1
    assert "10/10" in report(tmp_path)
    execute_matrix(*args, reviewer=result, check_tools=False)
    assert len(calls) == 11
    with pytest.raises(ValueError, match="manifest differs"):
        execute_matrix(*args[:-1], "changed snapshot", reviewer=result, check_tools=False)
