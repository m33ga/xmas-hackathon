"""One review of one change set revision with one model and mode (contract 7)."""

import time
import uuid
from datetime import UTC, datetime

from pydantic_ai import Agent
from pydantic_ai.output import PromptedOutput, ToolOutput

from coliziune.contracts import ChangeSet, ModelEntry, ReviewResult, Usage, risk_score
from coliziune.contracts.review import Mode
from coliziune.harness.grounding import ground
from coliziune.harness.output import ModelReview
from coliziune.harness.prompts import INSTRUCTIONS, change_set_prompt
from coliziune.harness.registry import build_model

IMPLEMENTED_MODES: tuple[Mode, ...] = ("bare",)


class NotReviewable(ValueError):
    """The change set has no operations to review."""


def output_spec(entry: ModelEntry) -> ToolOutput[ModelReview] | PromptedOutput[ModelReview]:
    """Native models answer through the OpenAI tools field; others write JSON checked against the schema."""
    if entry.tool_calling == "native":
        return ToolOutput(ModelReview, name="final_result")
    return PromptedOutput(ModelReview)


def run_review(change_set: ChangeSet, entry: ModelEntry, mode: Mode, *, hardware: str) -> ReviewResult:
    if change_set.status != "reviewable":
        raise NotReviewable(f"change set {change_set.id} revision {change_set.revision} has no operations")
    if mode not in IMPLEMENTED_MODES:
        raise NotImplementedError(f"mode {mode!r} is not implemented yet; available: {IMPLEMENTED_MODES}")

    agent = Agent(build_model(entry), instructions=INSTRUCTIONS, output_type=output_spec(entry))
    started = time.perf_counter()
    run = agent.run_sync(change_set_prompt(change_set))
    seconds = time.perf_counter() - started

    grounded = ground(run.output, retrieved=None)
    usage = run.usage
    return ReviewResult(
        review_id=uuid.uuid4(),
        change_set_id=change_set.id,
        revision=change_set.revision,
        model=entry.id,
        mode=mode,
        findings=grounded.findings,
        affected=grounded.affected,
        risk_score=risk_score(grounded.findings),
        grounding=grounded.grounding,
        usage=Usage(
            tokens_in=usage.input_tokens,
            tokens_out=usage.output_tokens,
            tool_calls=usage.tool_calls,
            seconds=round(seconds, 3),
        ),
        hardware=hardware,
        finished_at=datetime.now(UTC),
    )
