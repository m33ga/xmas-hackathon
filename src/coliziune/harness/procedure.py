"""Harness mode: the fixed review procedure of docs/architecture.md, with MCP tools.

1. Load the current text of every changed provision.
2. Run the rule-based checks; their findings are facts, not model output.
3. Fetch who cites each changed provision.
4. Let the model make up to `budget` more tool calls, natively or through structured actions.
5. Grounding guard: citations not retrieved in this run are rejected (a retrieved provision cited with
   another date is resolved to its retrieved version), and the model is asked once to fix the rest; what
   is still ungrounded is dropped.
6. The model's grounded findings and the checks' findings are merged: one finding per kind and target,
   the richer one, with the citations of both.
"""

from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError
from pydantic_ai import Agent
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models import Model
from pydantic_ai.output import PromptedOutput, ToolOutput
from pydantic_ai.usage import RunUsage, UsageLimits

from coliziune.contracts import ChangeSet, Finding, Grounding, ModelEntry
from coliziune.harness.errors import ReviewFailed, ToolServerUnavailable
from coliziune.harness.grounding import guard, merge
from coliziune.harness.output import RETRIES, Action, ModelReview
from coliziune.harness.prompts import (
    HARNESS_RULES,
    INSTRUCTIONS,
    citable_block,
    harness_prompt,
    repair_message,
    tools_block,
)
from coliziune.harness.results import as_list, result_text
from coliziune.harness.retrieval import tools_url
from coliziune.harness.session import BUDGET_USED_UP, BudgetedToolset, ToolFailed, ToolSession

CITING_LIMIT = 10


@dataclass(frozen=True)
class HarnessOutcome:
    findings: list[Finding]
    affected: list[str]
    grounding: Grounding
    usage: RunUsage
    tool_calls: int


async def harness_review(
    change_set: ChangeSet, entry: ModelEntry, model: Model, toolset: MCPToolset, budget: int
) -> HarnessOutcome:
    session = ToolSession(toolset, as_of=change_set.base_date.isoformat(), budget=budget)
    try:
        await toolset.__aenter__()
    except (RuntimeError, OSError) as error:
        raise ToolServerUnavailable(
            f"cannot reach the MCP tool server ({error}). Start it, or set TOOLS_URL (now {tools_url()})."
        ) from error
    try:
        await session.load_tools()
        targets = list(dict.fromkeys(op.target for op in change_set.ops))
        current = await _each(session, "get_provision", targets, lambda t: {"id": t})
        checks = await _checks(session, change_set)
        citing = await _each(session, "who_cites", targets, lambda t: {"id": t, "limit": CITING_LIMIT})
        prompt = harness_prompt(change_set, current, checks, citing, budget, session.retrieved)

        usage = RunUsage()
        if entry.tool_calling == "native":
            answer, history = await _native(model, entry, session, prompt, usage)
        else:
            answer, history = await _structured(model, session, prompt, usage)
        grounded = await guard(
            answer,
            session.retrieved,
            lambda unresolved: _repair(model, entry, history, unresolved, session, usage),
        )
    finally:
        await toolset.__aexit__(None, None, None)

    return HarnessOutcome(
        findings=merge(checks, grounded.findings),
        affected=grounded.affected,
        grounding=grounded.grounding,
        usage=usage,
        tool_calls=session.calls,
    )


async def _each(session: ToolSession, tool: str, targets: list[str], args: Any) -> dict[str, Any]:
    """One procedure call per changed provision; a provision the tool cannot find is left out."""
    if not session.has(tool):
        return {}
    results = {}
    for target in targets:
        try:
            results[target] = await session.call(tool, args(target))
        except ToolFailed:
            continue
    return results


async def _checks(session: ToolSession, change_set: ChangeSet) -> list[Finding]:
    """Rule-based findings. A change set the tool server does not know (a file) simply has none yet."""
    if not session.has("run_checks"):
        return []
    try:
        raw = await session.call("run_checks", {"change_set_id": change_set.id})
        return [Finding.model_validate(item) for item in as_list(raw)]
    except (ToolFailed, ValidationError):
        return []


def _output(entry: ModelEntry) -> ToolOutput[ModelReview] | PromptedOutput[ModelReview]:
    if entry.tool_calling == "native":
        return ToolOutput(ModelReview, name="final_result")
    return PromptedOutput(ModelReview)


async def _native(
    model: Model, entry: ModelEntry, session: ToolSession, prompt: str, usage: RunUsage
) -> tuple[ModelReview, list[ModelMessage]]:
    """Pydantic AI runs the tool loop; every call goes through the session's budget."""
    agent = Agent(
        model,
        instructions=INSTRUCTIONS + HARNESS_RULES,
        output_type=_output(entry),
        toolsets=[BudgetedToolset(wrapped=session.toolset, session=session)],
        retries=RETRIES,
    )
    limits = UsageLimits(request_limit=2 * session.budget + 4)
    try:
        run = await agent.run(prompt, usage=usage, usage_limits=limits)
    except UsageLimitExceeded as error:
        raise ReviewFailed(f"the model kept calling tools past its budget ({error})") from error
    return run.output, run.all_messages()


async def _structured(
    model: Model, session: ToolSession, prompt: str, usage: RunUsage
) -> tuple[ModelReview, list[ModelMessage]]:
    """The harness runs the loop: each step the model returns one validated action as JSON."""
    instructions = (
        INSTRUCTIONS
        + HARNESS_RULES
        + "\n"
        + tools_block({name: session.descriptions[name] for name in session.explore_tools}, session.schemas)
    )
    agent = Agent(model, instructions=instructions, retries=RETRIES)
    history: list[ModelMessage] | None = None
    message = prompt
    for step in range(2 * session.budget + 2):
        last = session.model_calls >= session.budget or step == 2 * session.budget + 1
        output: Any = PromptedOutput(ModelReview) if last else PromptedOutput(Action)
        run = await agent.run(message, message_history=history, output_type=output, usage=usage)
        history = run.all_messages()
        action = run.output
        if isinstance(action, ModelReview):
            return action, history
        if action.action == "finish" and action.review is not None:
            return action.review, history
        seen = set(session.retrieved)
        result = await session.model_call(action.tool or "", action.args)
        message = f"Result of {action.tool}:\n{result_text(result)}"
        if new := session.retrieved - seen:
            message += "\n" + citable_block(new, "New version ids you may cite")
        if session.model_calls >= session.budget:
            message += f"\n{BUDGET_USED_UP}"
    raise ReviewFailed("the model did not finish")  # unreachable: the last step only accepts a review


async def _repair(
    model: Model,
    entry: ModelEntry,
    history: list[ModelMessage],
    rejected: int,
    session: ToolSession,
    usage: RunUsage,
) -> ModelReview:
    """The one chance to fix citations: same conversation, no more tools."""
    message = repair_message(rejected, session.retrieved)
    agent = Agent(
        model, instructions=INSTRUCTIONS + HARNESS_RULES, output_type=_output(entry), retries=RETRIES
    )
    run = await agent.run(message, message_history=history, usage=usage)
    return run.output
