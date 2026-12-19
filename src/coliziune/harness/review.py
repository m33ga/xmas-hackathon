"""One review of one change set revision with one model and mode (contract 7)."""

import asyncio
import time
import uuid
from datetime import UTC, datetime

from pydantic_ai import Agent
from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.output import PromptedOutput, ToolOutput

from coliziune.contracts import ChangeSet, ModelEntry, ReviewResult, SearchHit, Usage, risk_score
from coliziune.contracts.review import Mode
from coliziune.harness.errors import ModelUnavailable, NotReviewable, ServiceUnavailable
from coliziune.harness.grounding import ground
from coliziune.harness.output import ModelReview
from coliziune.harness.prompts import INSTRUCTIONS, change_set_prompt
from coliziune.harness.registry import build_model
from coliziune.harness.retrieval import SEARCH_TOOLS, default_toolset, queries, retrieve

__all__ = ["NotReviewable", "ServiceUnavailable", "review", "run_review"]

IMPLEMENTED_MODES: tuple[Mode, ...] = ("bare", "rag")
RAG_LIMIT = 8
"""Chunks pasted into the prompt in rag mode."""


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
) -> ReviewResult:
    """Synchronous wrapper around `review`."""
    return asyncio.run(review(change_set, entry, mode, hardware=hardware, toolset=toolset))


async def review(
    change_set: ChangeSet,
    entry: ModelEntry,
    mode: Mode,
    *,
    hardware: str,
    toolset: MCPToolset | None = None,
) -> ReviewResult:
    """Review a change set. `toolset` reaches the MCP tool server; by default it is built from TOOLS_URL."""
    if change_set.status != "reviewable":
        raise NotReviewable(f"change set {change_set.id} revision {change_set.revision} has no operations")
    if mode not in IMPLEMENTED_MODES:
        raise NotImplementedError(f"mode {mode!r} is not implemented yet; available: {IMPLEMENTED_MODES}")

    started = time.perf_counter()
    context: list[SearchHit] = []
    harness_calls = 0
    if mode == "rag":
        context = await retrieve(toolset or default_toolset(), change_set, limit=RAG_LIMIT)
        harness_calls = len(queries(change_set)) * len(SEARCH_TOOLS)

    agent = Agent(build_model(entry), instructions=INSTRUCTIONS, output_type=output_spec(entry))
    try:
        run = await agent.run(change_set_prompt(change_set, context))
    except ModelAPIError as error:
        raise ModelUnavailable(
            f"model {entry.id!r} at {entry.endpoint} did not answer ({error}). Is the model server running?"
        ) from error
    seconds = time.perf_counter() - started

    grounded = ground(run.output, retrieved={hit.version for hit in context})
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
            tool_calls=usage.tool_calls + harness_calls,
            seconds=round(seconds, 3),
        ),
        hardware=hardware,
        finished_at=datetime.now(UTC),
    )
