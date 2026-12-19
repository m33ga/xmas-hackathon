"""What the model is asked to return.

The shape is looser than contract 6 on purpose: citations and targets are plain strings, so a model that
invents a citation is not silently corrected by validation retries. The grounding step decides what is kept
and counts what is not, which is what the benchmark measures.
"""

from typing import Literal

from pydantic import BaseModel, Field

from coliziune.contracts.finding import FindingKind, Severity


class ModelFinding(BaseModel):
    kind: FindingKind
    severity: Severity
    title: str = Field(description="Short title, in Romanian")
    explanation: str = Field(description="Why this is a problem, in Romanian, with the provisions behind it")
    target: str = Field(description="Provision id of the changed provision this finding is about")
    citations: list[str] = Field(
        default_factory=list,
        description="Version ids ('{provision id}@{YYYY-MM-DD}') of the provisions the finding rests on",
    )


class ModelReview(BaseModel):
    findings: list[ModelFinding] = Field(default_factory=list)
    affected: list[str] = Field(
        default_factory=list,
        description="Provision ids, other than the changed ones, whose meaning or effect the change alters",
    )


OutputMode = Literal["native", "structured"]
