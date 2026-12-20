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
    """What a golden case is scored against; which fields matter depends on the task.

    A case with no expected findings is a clean case: any finding of a checked kind is a false alarm.
    """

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
    tags: list[str] = Field(
        default_factory=list, description="How the case was built, e.g. 'repeal_cited'; for breakdowns"
    )


class Scores(ContractModel):
    """Scores of one case; recall and precision are None when the task does not use them.

    Findings are scored on the kinds the golden set labels (`scored_kinds` in `coliziune.bench.scoring`);
    findings of other kinds are neither right nor wrong. `invalid_citations` counts citations the model
    wrote that are malformed, not in the corpus, or (harness mode) rejected by the grounding guard.
    """

    recall: float | None = Field(default=None, ge=0, le=1)
    precision: float | None = Field(default=None, ge=0, le=1)
    invalid_citations: int = Field(default=0, ge=0)
    true_positives: int = Field(default=0, ge=0)
    false_positives: int = Field(default=0, ge=0)
    false_negatives: int = Field(default=0, ge=0)
    false_alarm: bool | None = Field(default=None, description="Clean cases only: a checked finding")
    affected_recall: float | None = Field(default=None, ge=0, le=1)
    affected_precision: float | None = Field(default=None, ge=0, le=1)
    citations: int = Field(default=0, ge=0, description="Citations the model wrote, before any guard")
    delivered_citations: int = Field(default=0, ge=0, description="Citations in the delivered findings")
    delivered_invalid: int = Field(default=0, ge=0, description="Delivered citations not in the corpus")


class GpuMeasurement(ContractModel):
    """GPU readings sampled while one review ran (nvidia-smi), for energy per review."""

    energy_wh: float = Field(ge=0)
    mean_power_w: float = Field(ge=0)
    peak_memory_mib: int = Field(ge=0)
    samples: int = Field(ge=0)


class RunResultLine(ContractModel):
    """One line of `bench/runs/{run_id}/results.jsonl`: one case, model, mode and repeat.

    A review that failed (no valid output, a model error) has `result` None and `error` set; it is scored
    as a review with no findings, never left out (docs/evaluation.md, fairness).
    """

    case_id: str
    model: str
    mode: Mode
    repeat: int = Field(default=1, ge=1)
    result: ReviewResult | None
    error: str | None = None
    scores: Scores
    gpu: GpuMeasurement | None = None
    git_commit: str | None = None
    """The code the review ran with (`-dirty` when the checkout had changes); None in lines written before
    it was recorded, which ran with the commit in `meta.json`."""

    @model_validator(mode="after")
    def _matches_result(self) -> Self:
        if self.result is None:
            if not self.error:
                raise ValueError("a line without a result must say why in 'error'")
            return self
        if (self.model, self.mode) != (self.result.model, self.result.mode):
            raise ValueError("model and mode must match the review result")
        return self
