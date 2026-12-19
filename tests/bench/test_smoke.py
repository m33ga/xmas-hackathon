import json
from pathlib import Path

from coliziune.bench.scoring import score
from coliziune.bench.smoke import build_smoke
from coliziune.contracts import ChangeSet, Expected, ExpectedFinding, GoldenCase, ReviewResult, provision_id

ROOT = Path(__file__).resolve().parents[2]


def test_smoke_is_reproducible():
    path = ROOT / "bench/golden/smoke.jsonl"
    saved = [GoldenCase.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert saved == build_smoke(ROOT)
    assert len(saved) == len({case.id for case in saved}) == 5
    assert all(case.checked_by is None for case in saved)
    assert any(not case.expected.findings and case.task == "category_change" for case in saved)


def test_scoring_existing_fixture_reviews():
    # This harness fixture is separate from the historical 2009 corpus fixture.
    change_set = ChangeSet.model_validate_json(
        (ROOT / "tests/harness/change_set.json").read_text(encoding="utf-8")
    )
    target = str(provision_id("cp", art=324, alin=1))
    case = GoldenCase(
        id="fixture-score",
        task="category_change",
        change_set=change_set,
        expected=Expected(findings=[ExpectedFinding(kind="category_change", target=target)]),
        derived_from="tests/harness/sample_tools.py: separate scripted fixture",
    )
    for mode in ("bare", "rag", "harness"):
        result = ReviewResult.model_validate_json(
            (ROOT / f"tests/fixtures/reviews/{mode}.json").read_text(encoding="utf-8")
        )
        scored = score(case, result)
        assert scored.recall == scored.precision == float(mode == "harness")
        assert scored.invalid_citations == result.grounding.rejected


def test_negative_control_and_duplicate_findings():
    cases = build_smoke(ROOT)
    case = next(case for case in cases if case.id == "smoke-cp326-no-category")
    data = json.loads((ROOT / "tests/fixtures/reviews/harness.json").read_text(encoding="utf-8"))
    data.update(change_set_id=case.change_set.id, findings=[], risk_score=6)
    result = ReviewResult.model_validate(data)
    assert score(case, result).precision == score(case, result).recall == 1
    test_finding = json.loads((ROOT / "tests/fixtures/reviews/harness.json").read_text(encoding="utf-8"))[
        "findings"
    ][0]
    test_finding["target"] = case.change_set.ops[0].target
    data.update(findings=[test_finding, test_finding], risk_score=66)
    false_alarm = score(case, ReviewResult.model_validate(data))
    assert false_alarm.recall == 1
    assert false_alarm.precision == 0
