"""Parse the lines of a code into provisions (contract 1 ids), as printed.

- An article starts at a bold `Articolul N. Caption` line; bold lines right after it continue the caption.
- Any other bold line is a structural heading (part, title, chapter, section) and is not a provision.
- In the body, a line starting with `(n)` is an alineat, `n)` a point, `x)` a letter, and a line starting
  with `se pedepseşte`/`se pedepsesc` a sanction, which belongs to its alineat (or to the article).
  Other lines continue the paragraph that is open.
- A marker only opens a unit when it comes after the previous sibling in numbering, within a few steps
  (units repealed before the base text are simply absent), and the line before it does not end in a
  reference word such as `alin.`; otherwise the line is a wrapped continuation.

Each version holds the full text of its provision, children included, one paragraph per line; an article
starts with `Articolul N. Caption` (tests/fixtures/README.md).
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from coliziune.contracts.ids import ProvisionId, normalize_unit_value
from coliziune.contracts.ids import Unit as IdUnit
from coliziune.corpus.text import join_wrapped, normalise
from coliziune.extract import Line

SUP = "⁰¹²³⁴⁵⁶⁷⁸⁹"
_ARTICLE_RE = re.compile(rf"^Articolul\s+(\d+[{SUP}]*)\s*\.\s*(.*)$")
_MARKERS = (
    ("alin", re.compile(rf"^\((\d+[{SUP}]*)\)\s*\S")),
    ("pct", re.compile(rf"^(\d+[{SUP}]*)\)\s+\S")),
    ("lit", re.compile(rf"^([a-z][{SUP}]*)\)\s+\S")),
)
_SANCTION_RE = re.compile(r"^se\s+pedeps", re.IGNORECASE)
_REFERENCE_END_RE = re.compile(r"(?:\b(?:alin|art|lit|pct)\.|\b(?:alineatul|articolul|litera|punctul))\s*$")
_PARENTS = {"alin": ("art",), "pct": ("alin", "art"), "lit": ("pct", "alin", "art")}
MAX_STEP = 4
"""How far the numbering may jump between siblings (repealed units are absent from the printed text)."""


@dataclass
class Unit:
    kind: str
    value: str
    caption: list[str] = field(default_factory=list)
    paragraphs: list[list[str]] = field(default_factory=list)
    """Own paragraphs before the children, each as its physical lines."""
    children: list["Unit"] = field(default_factory=list)
    tail: list[list[str]] = field(default_factory=list)
    """Own paragraphs after the children (a sanction after the letters)."""

    def heading(self) -> str:
        return join_wrapped(self.caption)

    def own_text(self) -> str:
        return "\n".join(join_wrapped(p) for p in [*self.paragraphs, *self.tail])

    def text(self) -> str:
        rows = [f"Articolul {self.value}. {self.heading()}".rstrip()] if self.kind == "art" else []
        rows += [join_wrapped(p) for p in self.paragraphs]
        rows += [child.text() for child in self.children]
        rows += [join_wrapped(p) for p in self.tail]
        return "\n".join(row for row in rows if row)


@dataclass(frozen=True, slots=True)
class Provision:
    id: str
    parent_id: str | None
    ordinal: int
    heading: str | None
    text: str
    own_text: str
    """The provision's own words, without its children: where its references are read from."""


@dataclass
class ParsedAct:
    provisions: list[Provision]
    problems: list[str]

    def by_id(self) -> dict[str, Provision]:
        return {p.id: p for p in self.provisions}


class _Parser:
    def __init__(self) -> None:
        self.articles: list[Unit] = []
        self.stack: list[Unit] = []  # the open article, then its open alineat, point, letter
        self.paragraph: list[str] | None = None  # where a continuation line goes
        self.in_caption = False
        self.previous = ""

    def feed(self, line: Line) -> None:
        text = normalise(line.text)
        if not text:
            return
        if line.bold:
            self._bold(text)
        elif self.stack:
            self._body(text)
        self.previous = text

    def _bold(self, text: str) -> None:
        if match := _ARTICLE_RE.match(text):
            article = Unit("art", match.group(1), caption=[match.group(2)] if match.group(2) else [])
            self.articles.append(article)
            self.stack, self.paragraph, self.in_caption = [article], None, True
        elif self.in_caption:
            self.stack[0].caption.append(text)
        else:  # a structural heading closes the article
            self.stack, self.paragraph, self.in_caption = [], None, False

    def _body(self, text: str) -> None:
        self.in_caption = False
        if self._open(text):
            return
        if _SANCTION_RE.match(text):
            owner = next(u for u in reversed(self.stack) if u.kind in ("alin", "art"))
            owner.tail.append([text])
            self.paragraph = owner.tail[-1]
        elif self.paragraph is not None:
            self.paragraph.append(text)
        else:
            unit = self.stack[-1]
            unit.paragraphs.append([text])
            self.paragraph = unit.paragraphs[-1]

    def _open(self, text: str) -> bool:
        if _REFERENCE_END_RE.search(self.previous):
            return False
        for kind, pattern in _MARKERS:
            match = pattern.match(text)
            if match is None:
                continue
            parents = [i for i, u in enumerate(self.stack) if u.kind in _PARENTS[kind]]
            if not parents:  # e.g. an alineat marker inside the text of a letter: a continuation
                continue
            index = parents[-1]
            parent = self.stack[index]
            siblings = [c for c in parent.children if c.kind == kind]
            if not follows(kind, siblings[-1].value if siblings else None, match.group(1)):
                return False
            marker_end = text.index(")") + 1
            text = f"{text[:marker_end]} {text[marker_end:].lstrip()}"  # `(1)Crearea` reads `(1) Crearea`
            unit = Unit(kind, match.group(1), paragraphs=[[text]])
            parent.children.append(unit)
            self.stack[index + 1 :] = [unit]
            self.paragraph = unit.paragraphs[-1]
            return True
        return False


def parse_code(lines: Sequence[Line], act: str) -> ParsedAct:
    """Provisions of a code from its cleaned lines (see `coliziune.corpus.segment.clean`)."""
    parser = _Parser()
    for line in lines:
        parser.feed(line)
    provisions: list[Provision] = []
    problems: list[str] = []
    seen: set[str] = set()
    for article in parser.articles:
        value = normalize_unit_value("art", article.value)
        try:
            _flatten(article, None, int(value.split("-")[0]), act, provisions, seen)
        except ValueError as error:
            problems.append(f"art. {article.value}: {error}")
    return ParsedAct(provisions, problems)


def _key(kind: str, value: str) -> tuple[int, int]:
    base = value.rstrip(SUP)
    sup = value[len(base) :].translate(str.maketrans(SUP, "0123456789"))
    number = ord(base) - ord("a") + 1 if kind == "lit" else int(base)
    return number, int(sup) if sup else 0


def follows(kind: str, previous: str | None, value: str) -> bool:
    """Whether `value` can come after the sibling `previous` (None for the first one)."""
    number, sup = _key(kind, value)
    if previous is None:
        return sup == 0 and number <= MAX_STEP
    prev_number, prev_sup = _key(kind, previous)
    if number == prev_number:
        return prev_sup < sup <= prev_sup + MAX_STEP
    return prev_number < number <= prev_number + MAX_STEP


def _flatten(
    unit: Unit, parent: ProvisionId | None, ordinal: int, act: str, out: list[Provision], seen: set[str]
) -> None:
    value = normalize_unit_value(unit.kind, unit.value)  # type: ignore[arg-type]
    pid = ProvisionId(act, (*(parent.units if parent else ()), IdUnit(unit.kind, value)))  # type: ignore[arg-type]
    key = str(pid)
    if key in seen:
        raise ValueError(f"{key} appears twice")
    seen.add(key)
    out.append(
        Provision(
            id=key,
            parent_id=str(parent) if parent else None,
            ordinal=ordinal,
            heading=(unit.heading() or None) if unit.kind == "art" else None,
            text=unit.text(),
            own_text=unit.own_text(),
        )
    )
    for position, child in enumerate(unit.children, 1):
        _flatten(child, pid, position, act, out, seen)
