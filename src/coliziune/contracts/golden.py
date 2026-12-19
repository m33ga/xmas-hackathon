"""Golden set and run results (contract 10)."""

from typing import Literal, Self

from pydantic import Field, model_validator

from coliziune.contracts.base import ContractModel
from coliziune.contracts.change_set import ChangeSet
from coliziune.contracts.finding import FindingKind
from coliziune.contracts.ids import ProvisionIdStr
from coliziune.contracts.review import Mode, ReviewResult

Task = Literal["affected_provisions", "broken_reference", "category_change", "limitation_change", "question"]


class ExpectedFinding(ContractModel):
    """A finding the review should produce, matched on kind and target."""

    kind: FindingKind
    target: ProvisionIdStr


class Expected(ContractModel):
    """What a golden case is scored against; which fields matter depends on the task."""

    affected: list[ProvisionIdStr] = Field(default_factory=list)
    findings: list[ExpectedFinding] = Field(default_factory=list)
    answer_ids: list[ProvisionIdStr] = Field(default_factory=list, description="For task 'question'")


class GoldenCase(ContractModel):
    """One line of `bench/golden/*.jsonl`."""

    id: str = Field(min_length=1)
    task: Task
    change_set: ChangeSet
    expected: Expected
    derived_from: str
    checked_by: str | None = None


class Scores(ContractModel):
    """Scores of one case; recall and precision are None when the task does not use them."""

    recall: float | None = Field(default=None, ge=0, le=1)
    precision: float | None = Field(default=None, ge=0, le=1)
    invalid_citations: int = Field(default=0, ge=0)


class RunResultLine(ContractModel):
    """One line of `bench/runs/{run_id}/results.jsonl`: one case, model and mode."""

    case_id: str
    model: str
    mode: Mode
    result: ReviewResult
    scores: Scores

    @model_validator(mode="after")
    def _matches_result(self) -> Self:
        if (self.model, self.mode) != (self.result.model, self.result.mode):
            raise ValueError("model and mode must match the review result")
        return self
