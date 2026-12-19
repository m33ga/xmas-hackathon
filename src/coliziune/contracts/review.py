"""Review request and result (contract 7)."""

from collections.abc import Iterable
from typing import Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from coliziune.contracts.base import ContractModel
from coliziune.contracts.change_set import ChangeSetId
from coliziune.contracts.finding import Finding
from coliziune.contracts.ids import ProvisionIdStr

Mode = Literal["bare", "rag", "harness"]

RISK_BASE = 6
RISK_WEIGHTS: dict[str, int] = {"high": 30, "medium": 15, "low": 8}
RISK_MAX = 100


def risk_score(findings: Iterable[Finding]) -> int:
    """`min(100, 6 + 30*high + 15*medium + 8*low)` over the findings' severities."""
    return min(RISK_MAX, RISK_BASE + sum(RISK_WEIGHTS[finding.severity] for finding in findings))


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
    """A finished review. `risk_score` must equal `risk_score(findings)`."""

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
    def _score_matches_findings(self) -> Self:
        expected = risk_score(self.findings)
        if self.risk_score != expected:
            raise ValueError(f"risk_score {self.risk_score} does not match findings (expected {expected})")
        return self
