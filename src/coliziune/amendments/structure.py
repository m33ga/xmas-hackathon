"""Split amending text into articles (Art. I, Art. II), numbered points and clauses.

A point may hold several clauses under one heading ("La articolul 21:" followed by one line per change).
New text is usually quoted with „...”; inside quotes nothing is split. Some drafts leave the new text
unquoted; then a clause ends at a line ending in `.` or `;` followed by a line that starts a new instruction.
"""

import re
from dataclasses import dataclass, field

_ARTICLE_RE = re.compile(
    r"^(?:Art(?:\.|icolul)\s*(?P<roman>[IVXLC]+)\.?|Articol(?:ul)?\s+(?P<single>unic)\.?)\s*[\u2013-]\s*",
    re.MULTILINE,
)
_POINT_START = (
    r"(?:La\s|Art\.\s|Articolul\s|Articolele\s|După\s|Se\s|Alineatul\s|Litera\s|Punctul\s|Textul\s|Cuvintele\s"
    r"|Cuvântul\s|Denumirea\s|Anexa\s|Titlul\s|Capitolul\s|Secțiunea\s|Partea\s|În\s|Înainte\s)"
)
_CLAUSE_START_RE = re.compile(
    r"^[\u2013•-]?\s*(?:"
    r"la\s+(?:alineatul|alin\.|articolul|art\.|litera|lit\.|punctul|pct\.)"
    r"|alineatul|alineatele|litera|literele|punctul|punctele"
    r"|articolul\s+(?:se\b|\d)"
    r"|se\s+(?:completează|introduce|adaugă|abrogă|exclud)"
    r"|după\s+(?:cuvintele|cuvântul|textul|alineatul|articolul|litera|punctul)"
    r"|sancțiunea|denumirea|dispoziția|partea\s+introductivă"
    r"|textul\s+„|cuvintele\s+„|cuvântul\s+„|primul\s+enunț|ultimul\s+enunț|enunțul"
    r")",
    re.IGNORECASE,
)
_NUMBERED_LINE_RE = re.compile(r"(\d+)\.[ \t]+(?=\S)")
_CLAUSE_END = (";", ".", ":", "”", "”;", "”.")
_AWAITS_CONTENT_RE = re.compile(r"(?:cuprins|conținut)\s*:\s*$")
_VERB_RE = re.compile(
    r"\b(?:va\s+avea|vor\s+avea|devine|devin|se\s+(?:completează|introduce|adaugă|abrogă|substituie|substitute"
    r"|înlocuiesc|înlocuiește|exclud|exclude|modifică))\b",
    re.IGNORECASE,
)
"""A clause is a sentence with its verb: before the verb, a new line that looks like an instruction
(`cuvintele „femeilor și”` / `se exclud.`) still continues the same clause."""


@dataclass
class Point:
    """One numbered point of an article, or the whole article when it has no points."""

    unit: str
    clauses: list[str] = field(default_factory=list)


@dataclass
class Article:
    """One article of the amending text (`Art. I`, `Articol unic`), with the act it amends named in its intro.

    `roman` is None when the text has no such articles at all, for example a single quoted instruction.
    """

    roman: str | None
    intro: str
    points: list[Point] = field(default_factory=list)


def split_articles(text: str) -> list[Article]:
    """Articles of the amending text; text without `Art. I` or `Articol unic` is read as one article."""
    matches = list(_ARTICLE_RE.finditer(text))
    if not matches:
        return [_article(None, text)]
    return [
        _article(m["roman"] or m["single"], text[m.end() : nxt.start() if nxt else len(text)])
        for m, nxt in zip(matches, [*matches[1:], None], strict=True)
    ]


def _article(roman: str | None, body: str) -> Article:
    prefix = f"art. {roman}" if roman else "art."
    points = _split_points(body)
    if not points:
        return Article(roman, body.strip(), [Point(prefix, split_clauses(body))])
    intro = body[: points[0][1]].strip()
    return Article(
        roman,
        intro,
        [Point(f"{prefix} pct. {number}", split_clauses(chunk)) for number, _, chunk in points],
    )


def _split_points(body: str) -> list[tuple[int, int, str]]:
    """Numbered points `1.`, `2.`, ... in sequence; a number out of sequence is part of the text.

    A line `N. Text` starts point N when N is the next number and either it is outside quoted new text
    and starts with a capital letter (`10. Legea se completează ...`), or it starts with a known
    instruction word (`13. Articolul 176¹:`), which also gets past a quote that a draft never closed.
    Numbered lines inside quoted new text, such as definitions `3. drepturi salariale - ...`, are not points.
    """
    starts: list[tuple[int, int, int]] = []
    expected = 1
    depth = 0
    offset = 0
    for line in body.splitlines(keepends=True):
        match = _NUMBERED_LINE_RE.match(line)
        if match is not None and int(match[1]) == expected:
            first = line[match.end() : match.end() + 1]
            known = re.match(_POINT_START, line[match.end() :], re.IGNORECASE) is not None
            if known or (depth == 0 and first.isupper()):
                starts.append((expected, offset, offset + match.end()))
                expected += 1
                depth = 0
        depth = max(0, depth + line.count("„") - line.count("”"))
        offset += len(line)
    if not starts:
        return []
    ends = [start for _, start, _ in starts[1:]] + [len(body)]
    return [
        (n, start, body[text_start:end]) for (n, start, text_start), end in zip(starts, ends, strict=True)
    ]


def _unquoted(lines: list[str]) -> str:
    """The text of a clause so far, without the words inside quotes."""
    return re.sub(r"„[^„”]*”", "„”", " ".join(lines))


def split_clauses(text: str) -> list[str]:
    """Clauses of one point, each as written (lines kept)."""
    clauses: list[list[str]] = []
    depth = 0
    previous = ""
    for raw in text.strip().splitlines():
        line = raw.strip()
        if not line:
            continue
        starts_clause = (
            clauses
            and depth == 0
            and previous.endswith(_CLAUSE_END)
            and _CLAUSE_START_RE.match(line) is not None
            and not _AWAITS_CONTENT_RE.search(previous)
            and (previous.endswith((";", ".", ":")) or _VERB_RE.search(_unquoted(clauses[-1])) is not None)
        )
        if not clauses or starts_clause:
            clauses.append([])
        clauses[-1].append(line)
        depth = max(0, depth + line.count("„") - line.count("”"))
        previous = line
    return ["\n".join(lines) for lines in clauses]
