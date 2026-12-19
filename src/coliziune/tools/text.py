"""Cutting texts for tool results: whole texts to `max_chars`, snippets around a match."""

SNIPPET_RADIUS = 120
"""Characters kept on each side of the matched words in a snippet."""
ELLIPSIS = "..."


def trim(text: str, max_chars: int) -> tuple[str, bool]:
    """`text` cut to `max_chars` characters, and whether it was cut."""
    if len(text) <= max_chars:
        return text, False
    return text[:max_chars], True


def window(text: str, start: int, end: int, radius: int = SNIPPET_RADIUS) -> str:
    """`text[start:end]` with up to `radius` characters on each side, and "..." where the text goes on."""
    left = max(0, start - radius)
    right = min(len(text), end + radius)
    before = ELLIPSIS if left > 0 else ""
    after = ELLIPSIS if right < len(text) else ""
    return f"{before}{text[left:right]}{after}"


_UNIT_WORDS = {"art": "art.", "alin": "alin.", "pct": "pct.", "lit": "lit."}


def cited_as(provision_id: str) -> str:
    """A provision id as a Romanian citation: `md/cp/art-60/alin-1/lit-a` is "art. 60 alin. (1) lit. a)"."""
    parts = []
    for unit in provision_id.split("/")[2:]:
        kind, _, value = unit.partition("-")
        value = value.replace("-", "^")
        if kind == "alin":
            value = f"({value})"
        elif kind == "lit":
            value = f"{value})"
        parts.append(f"{_UNIT_WORDS[kind]} {value}")
    return " ".join(parts)
