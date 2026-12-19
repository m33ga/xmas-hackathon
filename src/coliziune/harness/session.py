"""The harness's connection to the MCP tool server during one harness-mode review.

Every tool result passes through here, so the version ids the run has seen (the only ones a finding may
cite) are recorded in one place, whichever tool-calling path the model uses.
"""

from dataclasses import dataclass, field
from typing import Any

from pydantic_ai import RunContext
from pydantic_ai.exceptions import ModelRetry
from pydantic_ai.mcp import MCPError, MCPToolset
from pydantic_ai.toolsets import ToolsetTool, WrapperToolset

from coliziune.contracts.ids import VERSION_ID_RE
from coliziune.harness.grounding import provision_of

EXPLORE_TOOLS = (
    "get_provision",
    "get_article",
    "who_cites",
    "get_definitions",
    "get_history",
    "search_text",
    "search_semantic",
)
"""Tools the model may call itself. Change set and check tools are run by the procedure only."""

BUDGET_USED_UP = "The tool budget is used up. Write the final review now, from what you have."


def versions_in(value: Any) -> set[str]:
    """Every version id anywhere in a tool result."""
    if isinstance(value, str):
        return {value} if VERSION_ID_RE.fullmatch(value) else set()
    if isinstance(value, dict):
        return set().union(*(versions_in(v) for v in value.values())) if value else set()
    if isinstance(value, list | tuple):
        return set().union(*(versions_in(v) for v in value)) if value else set()
    return set()


def _provision_ids(args: dict[str, Any]) -> dict[str, Any]:
    """A version id given where a tool takes a provision `id` means that provision; `as_of` sets the date."""
    value = args.get("id")
    if isinstance(value, str) and VERSION_ID_RE.fullmatch(value):
        return {**args, "id": provision_of(value)}
    return args


class ToolFailed(Exception):
    """A tool call returned an error."""


@dataclass
class ToolSession:
    """An entered MCP toolset plus what this run has retrieved and spent."""

    toolset: MCPToolset
    as_of: str
    budget: int
    schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    descriptions: dict[str, str] = field(default_factory=dict)
    retrieved: set[str] = field(default_factory=set)
    calls: int = 0
    model_calls: int = 0

    async def load_tools(self) -> None:
        for tool in await self.toolset.list_tools():
            self.schemas[tool.name] = tool.input_schema or {}
            self.descriptions[tool.name] = tool.description or ""

    def has(self, name: str) -> bool:
        return name in self.schemas

    @property
    def explore_tools(self) -> list[str]:
        return [name for name in EXPLORE_TOOLS if self.has(name)]

    @property
    def offered_tools(self) -> list[str]:
        """The exploration tools while budget is left; none after, so the model can only answer."""
        return self.explore_tools if self.model_calls < self.budget else []

    async def call(self, name: str, args: dict[str, Any]) -> Any:
        """A call made by the procedure. Raises ToolFailed if the tool reports an error."""
        args = dict(args)
        if "as_of" in self.schemas.get(name, {}).get("properties", {}):
            args["as_of"] = self.as_of  # the whole review reads the law as of the change set's base date
        self.calls += 1
        try:
            result = await self.toolset.direct_call_tool(name, args)
        except (ModelRetry, MCPError) as error:
            raise ToolFailed(f"{name}: {error}") from error
        self.retrieved |= versions_in(result)
        return result

    async def model_call(self, name: str, args: dict[str, Any]) -> Any:
        """A call the model asked for: limited to the exploration tools and to the budget."""
        if name not in self.explore_tools:
            return {"error": f"no tool {name!r}; available: {', '.join(self.explore_tools)}"}
        if self.model_calls >= self.budget:
            return {"error": BUDGET_USED_UP}
        self.model_calls += 1
        try:
            return await self.call(name, _provision_ids(args))
        except ToolFailed as error:
            return {"error": str(error)}


@dataclass
class BudgetedToolset(WrapperToolset[Any]):
    """Native tool calling: offers the exploration tools and routes every call through the session."""

    session: ToolSession | None = None

    async def get_tools(self, ctx: RunContext[Any]) -> dict[str, ToolsetTool[Any]]:
        tools = await self.wrapped.get_tools(ctx)
        assert self.session is not None
        return {name: tool for name, tool in tools.items() if name in self.session.offered_tools}

    async def call_tool(
        self, name: str, tool_args: dict[str, Any], ctx: RunContext[Any], tool: ToolsetTool[Any]
    ) -> Any:
        assert self.session is not None
        return await self.session.model_call(name, tool_args)
