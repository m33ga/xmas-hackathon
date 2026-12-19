"""Reading MCP tool results, which servers return in slightly different shapes."""

import json
from typing import Any

MAX_RESULT_CHARS = 6000
"""Tool results shown to a model as text are cut to this length."""


def as_list(raw: Any) -> list[Any]:
    """A list result, given as a list, a {"result": [...]}-style wrapper, or JSON text of either."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return []
    if isinstance(raw, dict):
        for key in ("result", "hits", "findings"):
            if isinstance(raw.get(key), list):
                return raw[key]
        return []
    return list(raw) if isinstance(raw, list | tuple) else []


def result_text(result: Any) -> str:
    text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)
    if len(text) > MAX_RESULT_CHARS:
        return text[:MAX_RESULT_CHARS] + " ... (truncated)"
    return text
