from typing import Any

import pytest
from pydantic import ValidationError

from coliziune.contracts import Finding, ReviewResult, RunResultLine, risk_score
from tests.contracts.examples import FINDING, REVIEW_RESULT, RUN_RESULT_LINE


def findings(high: int = 0, medium: int = 0, low: int = 0) -> list[Finding]:
    """Independent findings: each on its own provision."""
    severities = ["high"] * high + ["medium"] * medium + ["low"] * low
    return [
        Finding.model_validate({**FINDING, "severity": s, "target": f"md/cp/art-{i + 1}"})
        for i, s in enumerate(severities)
    ]


@pytest.mark.parametrize(
    ("high", "medium", "low", "expected"),
    [
        (0, 0, 0, 0),
        (1, 0, 0, 50),
        (0, 1, 0, 20),
        (0, 0, 1, 7),
        (1, 1, 1, 63),
        (2, 0, 0, 75),
        (3, 0, 0, 88),
        (4, 0, 0, 94),
        (20, 0, 0, 99),
        (0, 0, 20, 77),
    ],
)
def test_risk_score_grows_with_independent_findings_and_stays_below_100(
    high: int, medium: int, low: int, expected: int
) -> None:
    assert risk_score(findings(high, medium, low)) == expected


def test_the_same_problem_counts_once_at_its_highest_severity() -> None:
    same = [
        Finding.model_validate({**FINDING, "severity": "medium"}),
        Finding.model_validate({**FINDING, "severity": "high", "source": "model"}),
    ]
    assert risk_score(same) == 50


def test_a_finding_without_sources_weighs_half() -> None:
    assert risk_score([Finding.model_validate({**FINDING, "severity": "high", "citations": []})]) == 25


def test_result_risk_score_is_derived_from_findings() -> None:
    stale = ReviewResult.model_validate({**REVIEW_RESULT, "risk_score": 42})
    assert stale.risk_score == risk_score(stale.findings)
    empty = ReviewResult.model_validate({**REVIEW_RESULT, "findings": [], "risk_score": 6})
    assert empty.risk_score == 0


@pytest.mark.parametrize(
    "changes",
    [
        {"mode": "agent"},
        {"finished_at": "2026-12-20T10:15:00"},
        {"review_id": "0b6f..."},
        {"affected": ["md/cf/articol-101"]},
        {"grounding": {"retrieved": -1, "cited": 0, "rejected": 0, "dropped": 0}},
        {"revision": 0},
    ],
)
def test_bad_result_rejected(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ReviewResult.model_validate({**REVIEW_RESULT, **changes})


@pytest.mark.parametrize(
    "changes",
    [
        {"citations": ["md/cp/art-16/alin-3"]},
        {"kind": "typo"},
        {"severity": "critical"},
        {"source": "human"},
    ],
)
def test_bad_finding_rejected(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Finding.model_validate({**FINDING, **changes})


def test_run_line_must_match_result() -> None:
    with pytest.raises(ValidationError, match="must match"):
        RunResultLine.model_validate({**RUN_RESULT_LINE, "mode": "rag"})
    with pytest.raises(ValidationError):
        RunResultLine.model_validate({**RUN_RESULT_LINE, "scores": {"recall": 1.5}})
