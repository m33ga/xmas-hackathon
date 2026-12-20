"""Review request and result (contract 7)."""

import math
from collections.abc import Iterable
from typing import Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from coliziune.contracts.base import ContractModel
from coliziune.contracts.change_set import ChangeSetId
from coliziune.contracts.finding import Finding
from coliziune.contracts.ids import ProvisionIdStr

Mode = Literal["bare", "rag", "harness"]

RISK_WEIGHTS: dict[str, float] = {"high": 0.5, "medium": 0.2, "low": 0.07}
UNSOURCED_FACTOR = 0.5
RISK_MAX = 100
_SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2}


def risk_score(findings: Iterable[Finding]) -> int:
    """How likely the change set needs attention, 0 to 99.

    Findings about the same problem (same `kind` and `target`) count once, at their highest severity
    and with all their citations. Each counted finding adds its weight (high 0.5, medium 0.2, low 0.07,
    halved when it cites nothing) to the risk that is left: `100 * (1 - prod(1 - w))`. So the score
    grows with every independent problem but never reaches 100, and a clean change set scores 0.
    """
    worst: dict[tuple[str, str], tuple[str, bool]] = {}
    for finding in findings:
        key = (finding.kind, finding.target)
        severity, sourced = worst.get(key, (finding.severity, False))
        if _SEVERITY_ORDER[finding.severity] > _SEVERITY_ORDER[severity]:
            severity = finding.severity
        worst[key] = (severity, sourced or bool(finding.citations))
    left = 1.0
    for severity, sourced in worst.values():
        weight = RISK_WEIGHTS[severity] * (1 if sourced else UNSOURCED_FACTOR)
        left *= 1 - weight
    return min(RISK_MAX - 1, math.floor(100 * (1 - left) + 0.5))


class ReviewRequest(ContractModel):
    """Ask for a review of one change set revision with one model and mode."""

    change_set_id: ChangeSetId
    revision: int | None = Field(default=None, ge=1, description="None means the latest revision")
    model: str | None = Field(
        default=None, description="Model id from the model registry; None means its default"
    )
    mode: Mode = "harness"
    tool_budget: int = Field(default=8, ge=0)


class Grounding(ContractModel):
    """Counts from the grounding guard."""

    retrieved: int = Field(ge=0)
    cited: int = Field(ge=0)
    rejected: int = Field(ge=0)
    dropped: int = Field(ge=0)


class Usage(ContractModel):
    """Cost of one review."""

    tokens_in: int = Field(ge=0)
    tokens_out: int = Field(ge=0)
    tool_calls: int = Field(ge=0)
    seconds: float = Field(ge=0)


class ReviewFindings(ContractModel):
    """What the model returns to the harness, before grounding and scoring."""

    findings: list[Finding] = Field(default_factory=list)
    affected: list[ProvisionIdStr] = Field(default_factory=list)


class ReviewResult(ContractModel):
    """A finished review. `risk_score` is always `risk_score(findings)`, recomputed on load."""

    schema_version: Literal[1] = 1
    review_id: UUID
    change_set_id: ChangeSetId
    revision: int = Field(ge=1)
    model: str
    mode: Mode
    findings: list[Finding] = Field(default_factory=list)
    affected: list[ProvisionIdStr] = Field(default_factory=list)
    risk_score: int = Field(ge=0, le=RISK_MAX)
    grounding: Grounding
    usage: Usage
    hardware: str
    finished_at: AwareDatetime

    @model_validator(mode="after")
    def _score_from_findings(self) -> Self:
        # Derived, not trusted: stored reviews scored with an older formula are re-scored on load.
        self.risk_score = risk_score(self.findings)
        return self
