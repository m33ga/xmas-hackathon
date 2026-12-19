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
