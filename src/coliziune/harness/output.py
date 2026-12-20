"""What the model is asked to return.

The shape is looser than contract 6 on purpose: citations and targets are plain strings, so a model that
invents a citation is not silently corrected by validation retries. The grounding step decides what is kept
and counts what is not, which is what the benchmark measures.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from coliziune.contracts.finding import FindingKind, Severity

RETRIES = 2
"""Validation retries for every review agent, in every mode: a small model that writes malformed JSON (a
stray closing brace after a complete answer is the common case) gets the error back and one more try
before the review fails. The same number for bare, rag and harness, so no mode is favoured."""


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


class Action(BaseModel):
    """Structured tool calling: one step of the loop the harness runs for models without native tools.

    Flat rather than a union, so a small model writes one simple object: {"action": "call", "tool", "args"}
    or {"action": "finish", "review"}.
    """

    action: Literal["call", "finish"]
    tool: str | None = Field(default=None, description="With 'call': name of one of the listed tools")
    args: dict[str, Any] = Field(default_factory=dict, description="With 'call': the tool's arguments")
    review: ModelReview | None = Field(default=None, description="With 'finish': the review")

    @model_validator(mode="after")
    def _complete(self) -> "Action":
        if self.action == "call" and not self.tool:
            raise ValueError("'call' needs 'tool'")
        if self.action == "finish" and self.review is None:
            raise ValueError("'finish' needs 'review'")
        return self
