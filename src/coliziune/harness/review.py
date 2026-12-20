"""One review of one change set revision with one model and mode (contract 7)."""

import time
import uuid
from datetime import UTC, datetime

from pydantic_ai import Agent
from pydantic_ai.exceptions import ModelAPIError, ModelHTTPError, UnexpectedModelBehavior
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.models import Model
from pydantic_ai.output import PromptedOutput, ToolOutput
from pydantic_ai.usage import RunUsage

from coliziune.contracts import ChangeSet, ModelEntry, ReviewResult, SearchHit, Usage, risk_score
from coliziune.contracts.review import Mode
from coliziune.harness import loop
from coliziune.harness.errors import ModelUnavailable, NotReviewable, ReviewFailed, ServiceUnavailable
from coliziune.harness.grounding import Grounded, ground, guard
from coliziune.harness.output import RETRIES, ModelReview
from coliziune.harness.procedure import harness_review
from coliziune.harness.prompts import INSTRUCTIONS, RAG_RULES, change_set_prompt, repair_message
from coliziune.harness.registry import build_model
from coliziune.harness.retrieval import default_toolset, rag_context

__all__ = ["NotReviewable", "ReviewFailed", "ServiceUnavailable", "review", "run_review"]

IMPLEMENTED_MODES: tuple[Mode, ...] = ("bare", "rag", "harness")
DEFAULT_TOOL_BUDGET = 8
"""Tool calls the model may make itself in harness mode (contract 7, `tool_budget`)."""
RAG_LIMIT = 8
"""Search chunks pasted into the prompt in rag mode, besides the changed and cited provisions."""


def output_spec(entry: ModelEntry) -> ToolOutput[ModelReview] | PromptedOutput[ModelReview]:
    """Native models answer through the OpenAI tools field; others write JSON checked against the schema."""
    if entry.tool_calling == "native":
        return ToolOutput(ModelReview, name="final_result")
    return PromptedOutput(ModelReview)


def run_review(
    change_set: ChangeSet,
    entry: ModelEntry,
    mode: Mode,
    *,
    hardware: str,
    toolset: MCPToolset | None = None,
    tool_budget: int = DEFAULT_TOOL_BUDGET,
) -> ReviewResult:
    """Synchronous wrapper around `review`."""
    return loop.run(
        review(change_set, entry, mode, hardware=hardware, toolset=toolset, tool_budget=tool_budget)
    )


async def review(
    change_set: ChangeSet,
    entry: ModelEntry,
    mode: Mode,
    *,
    hardware: str,
    toolset: MCPToolset | None = None,
    tool_budget: int = DEFAULT_TOOL_BUDGET,
) -> ReviewResult:
    """Review a change set.

    `toolset` reaches the MCP tool server (rag and harness modes); by default it is built from TOOLS_URL.
    `tool_budget` is how many tool calls the model may make itself in harness mode.
    """
    if change_set.status != "reviewable":
        raise NotReviewable(f"change set {change_set.id} revision {change_set.revision} has no operations")
    if mode not in IMPLEMENTED_MODES:
        raise NotImplementedError(f"mode {mode!r} is not implemented yet; available: {IMPLEMENTED_MODES}")

    started = time.perf_counter()
    model = build_model(entry)
    async with model:  # closes the model's HTTP connections inside the event loop
        try:
            if mode == "harness":
                outcome = await harness_review(
                    change_set, entry, model, toolset or default_toolset(), tool_budget
                )
                findings, affected, grounding = outcome.findings, outcome.affected, outcome.grounding
                usage, tool_calls = outcome.usage, outcome.tool_calls
            elif mode == "rag":
                context, tool_calls = await rag_context(
                    toolset or default_toolset(), change_set, limit=RAG_LIMIT
                )
                grounded, usage = await _rag(change_set, entry, model, context)
                findings, affected, grounding = grounded.findings, grounded.affected, grounded.grounding
            else:
                agent = Agent(
                    model, instructions=INSTRUCTIONS, output_type=output_spec(entry), retries=RETRIES
                )
                run = await agent.run(change_set_prompt(change_set))
                grounded = ground(run.output)  # the baseline: nothing enforced, invented citations counted
                findings, affected, grounding = grounded.findings, grounded.affected, grounded.grounding
                usage, tool_calls = run.usage, 0
        except ModelHTTPError as error:
            raise ModelUnavailable(
                f"model server at {entry.endpoint} refused the request for {entry.model!r} "
                f"(HTTP {error.status_code}: {error.body}). "
                "Is that model available (`coliziune models check`)?"
            ) from error
        except ModelAPIError as error:
            raise ModelUnavailable(
                f"model {entry.id!r} at {entry.endpoint} did not answer ({error}). "
                "Is the model server running?"
            ) from error
        except UnexpectedModelBehavior as error:
            raise ReviewFailed(f"model {entry.id!r} did not return a valid review ({error})") from error
    seconds = time.perf_counter() - started

    return ReviewResult(
        review_id=uuid.uuid4(),
        change_set_id=change_set.id,
        revision=change_set.revision,
        model=entry.id,
        mode=mode,
        findings=findings,
        affected=affected,
        risk_score=risk_score(findings),
        grounding=grounding,
        usage=Usage(
            tokens_in=usage.input_tokens,
            tokens_out=usage.output_tokens,
            tool_calls=tool_calls,
            seconds=round(seconds, 3),
        ),
        hardware=hardware,
        finished_at=datetime.now(UTC),
    )


async def _rag(
    change_set: ChangeSet, entry: ModelEntry, model: Model, context: list[SearchHit]
) -> tuple[Grounded, RunUsage]:
    """One answer from the pasted context, grounded in it, with one repair turn like harness mode."""
    usage = RunUsage()
    agent = Agent(
        model, instructions=INSTRUCTIONS + RAG_RULES, output_type=output_spec(entry), retries=RETRIES
    )
    run = await agent.run(change_set_prompt(change_set, context), usage=usage)
    allowed = {hit.version for hit in context}

    async def repair(unresolved: int) -> ModelReview:
        again = await agent.run(
            repair_message(unresolved, allowed), message_history=run.all_messages(), usage=usage
        )
        return again.output

    return await guard(run.output, allowed, repair), usage
