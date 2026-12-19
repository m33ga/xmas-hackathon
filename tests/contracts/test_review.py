from typing import Any

import pytest
from pydantic import ValidationError

from coliziune.contracts import Finding, ReviewResult, RunResultLine, risk_score
from tests.contracts.examples import FINDING, REVIEW_RESULT, RUN_RESULT_LINE


def findings(high: int = 0, medium: int = 0, low: int = 0) -> list[Finding]:
    counts = {"high": high, "medium": medium, "low": low}
    return [Finding.model_validate({**FINDING, "severity": s}) for s, n in counts.items() for _ in range(n)]


@pytest.mark.parametrize(
    ("high", "medium", "low", "expected"),
    [
        (0, 0, 0, 6),
        (1, 0, 0, 36),
        (0, 1, 0, 21),
        (0, 0, 1, 14),
        (1, 1, 1, 59),
        (2, 1, 0, 81),
        (3, 0, 0, 96),
        (3, 0, 1, 100),
        (4, 0, 0, 100),
        (0, 0, 20, 100),
    ],
)
def test_risk_score(high: int, medium: int, low: int, expected: int) -> None:
    assert risk_score(findings(high, medium, low)) == expected


def test_result_risk_score_must_match_findings() -> None:
    with pytest.raises(ValidationError, match="risk_score"):
        ReviewResult.model_validate({**REVIEW_RESULT, "risk_score": 42})
    empty = ReviewResult.model_validate({**REVIEW_RESULT, "findings": [], "risk_score": 6})
    assert empty.risk_score == 6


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
