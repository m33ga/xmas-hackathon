"""Text helpers for the corpus: normalisation (docs/data-pipeline.md) and joining wrapped lines."""

import re
from collections.abc import Iterable

_CEDILLA = str.maketrans("şţŞŢ", "șțȘȚ")
_CLITICS = frozenset(
    {"l", "le", "i", "o", "un", "mi", "ți", "și", "se", "ne", "vă", "am", "ai", "au", "a", "să"}
)
"""Words after a hyphen in Romanian ("a-l", "s-a", "într-o"): a line ending in "-" before one keeps it."""
_FIRST_WORD_RE = re.compile(r"[^\W\d_]+")


def normalise(text: str) -> str:
    """ș and ț with comma below, one space between words. î and â are kept as printed."""
    return " ".join(text.translate(_CEDILLA).split())


def dehyphenate(lines: Iterable[str]) -> list[str]:
    """Lines with words broken across them by a hyphen rejoined; other line breaks are kept."""
    out: list[str] = []
    for raw in lines:
        line = normalise(raw)
        if not line:
            continue
        if out and out[-1].endswith("-") and not out[-1].endswith(" -"):
            word = _FIRST_WORD_RE.match(line)
            if word and word.group().lower() in _CLITICS:
                out[-1] += line  # "a-" + "l face": the hyphen belongs to the words
                continue
            if word and line[0].islower():
                out[-1] = out[-1][:-1] + line
                continue
        out.append(line)
    return out


def join_wrapped(lines: Iterable[str]) -> str:
    """Physical lines of one paragraph as one line: a word broken across lines with a hyphen is rejoined."""
    out = ""
    for raw in lines:
        line = normalise(raw)
        if not line:
            continue
        if out.endswith("-") and not out.endswith(" -"):
            word = _FIRST_WORD_RE.match(line)
            if word and word.group().lower() in _CLITICS:
                out += line
            elif word and line[0].islower():
                out = out[:-1] + line
            else:
                out += line
        else:
            out = f"{out} {line}" if out else line
    return out
