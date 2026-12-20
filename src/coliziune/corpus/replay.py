"""Replay amending laws on a code: the operations of each law (contract 3) turned into new versions.

The code is held as its provisions, each with its full text (children included, one paragraph per line, as
in the corpus). An operation changes the unit it targets; the parent's text is then rewritten by replacing
the unit's block of lines, up to the article. Text given by a law (`replace`, `insert`) is parsed into
sub-units with the parser of the base text. Words are found with î/â and ş/ș folded together and runs of
spaces ignored, as when change sets are resolved; the law's own words are written as given.

Each law gives one new version of every unit it changed, valid from its entry into force. An operation
that cannot be applied changes nothing and is reported with the reason; nothing is guessed.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date

from coliziune.contracts import AmendmentOp
from coliziune.contracts.ids import ProvisionId
from coliziune.corpus.parse import SUP, Provision, Unit, _flatten, _Parser, parse_code
from coliziune.corpus.text import normalise
from coliziune.extract import Line

_FOLD = str.maketrans({"ş": "ș", "ţ": "ț", "Ş": "Ș", "Ţ": "Ț", "â": "î", "Â": "Î"})
_FROM_SUP = str.maketrans(SUP, "0123456789")


@dataclass
class Node:
    id: str
    parent: str | None
    heading: str | None
    text: str
    """Full text, children included; empty when repealed."""


@dataclass(frozen=True, slots=True)
class Version:
    provision_id: str
    valid_from: date
    text: str
    amended_by: str


@dataclass(frozen=True, slots=True)
class OpResult:
    op: AmendmentOp
    law: str
    on: date
    problem: str | None

    @property
    def applied(self) -> bool:
        return self.problem is None


_INSTRUCTION_RE = re.compile(
    r"\bse\s+(?:substituie|înlocuiește|înlocuiesc)\s+cu\s+(?:textul|cuvintele|cuvântul|cifra|cifrele)\b"
    r"|”\s*,?\s*iar\s+(?:textul|cuvintele|cuvântul|cifra|cifrele)\s+„"
    r"|”\s*[\u2013\u2014-]\s*cu\s+(?:textul|cuvintele|cuvântul|cifra|cifrele)\s+„",
    re.IGNORECASE,
)
"""Formulas of an amending instruction. Law text never holds them, so a new text that does is a parser
error (several changes read as one), and applying it would paste the instructions into the law."""


class Inapplicable(Exception):
    """The operation cannot be applied to the code as it stands; the message is the reason."""


@dataclass
class Replay:
    act: str
    nodes: dict[str, Node] = field(default_factory=dict)
    base_ids: set[str] = field(default_factory=set)
    versions: list[Version] = field(default_factory=list)
    results: list[OpResult] = field(default_factory=list)
    _changed: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_provisions(cls, act: str, provisions: Iterable[Provision]) -> "Replay":
        replay = cls(act)
        for p in provisions:
            replay.nodes[p.id] = Node(p.id, p.parent_id, p.heading, p.text)
        replay.base_ids = set(replay.nodes)
        return replay

    # ------------------------------------------------------------------ laws
    def apply_law(self, law: str, on: date, ops: Sequence[AmendmentOp]) -> list[OpResult]:
        """Apply the operations of one law in order; record the versions it makes."""
        results = []
        for op in ops:
            if ProvisionId.parse(op.target).act != self.act:
                continue
            snapshot = {pid: node.text for pid, node in self.nodes.items()}
            existing = set(self.nodes)
            changed = dict(self._changed)
            try:
                self._apply(op)
                problem = None
            except Inapplicable as error:
                problem = str(error)
                for pid in set(self.nodes) - existing:  # undo a half-applied operation
                    del self.nodes[pid]
                for pid, text in snapshot.items():
                    self.nodes[pid].text = text
                self._changed = changed
            results.append(OpResult(op, law, on, problem))
        for pid in sorted(self._changed):
            version = Version(pid, on, self.nodes[pid].text, law)
            self.versions = [v for v in self.versions if not (v.provision_id == pid and v.valid_from == on)]
            self.versions.append(version)
        self._changed.clear()
        self.results += results
        return results

    def new_provisions(self) -> list[Node]:
        return [node for pid, node in self.nodes.items() if pid not in self.base_ids]

    def ordinals(self) -> dict[str, int]:
        """Order among siblings for every provision: the article number, or the rank of the unit value."""
        out: dict[str, int] = {}
        groups: dict[str | None, list[str]] = {}
        for pid, node in self.nodes.items():
            groups.setdefault(node.parent, []).append(pid)
        for parent, ids in groups.items():
            ordered = sorted(ids, key=_sort_key)
            for rank, pid in enumerate(ordered, 1):
                leaf = ProvisionId.parse(pid).leaf
                out[pid] = int(leaf.value.split("-")[0]) if parent is None and leaf.kind == "art" else rank
        return out

    # ------------------------------------------------------------------ operations
    def _apply(self, op: AmendmentOp) -> None:
        if op.text and _INSTRUCTION_RE.search(op.text):
            raise Inapplicable("the new text holds amending instructions: several changes were read as one")
        if op.op == "insert":
            self._insert(op)
            return
        node = self.nodes.get(op.target)
        if node is None or not node.text:
            raise Inapplicable(f"target not in force: {op.target}")
        if op.op == "replace":
            self._replace(node, op.text or "")
        elif op.op == "repeal":
            for pid in self._descendants(node.id):
                self._mark(pid, "")
            self._set_text(node.id, "")
        elif op.op == "substitute":
            self._words(node, op.find or "", op.text or "")
        elif op.op == "delete_words":
            self._words(node, op.find or "", None)
        elif op.op == "append_words":
            self._append(node, op.text or "")
        else:
            raise Inapplicable(f"unknown operation {op.op}")

    def _insert(self, op: AmendmentOp) -> None:
        existing = self.nodes.get(op.target)
        if existing is not None and existing.text:
            raise Inapplicable(f"target already exists: {op.target}")
        position = op.position
        anchor_id = (position.after or position.before) if position is not None else None
        if anchor_id is None:
            raise Inapplicable("insert without a position")
        target = ProvisionId.parse(op.target)
        parent = str(target.parent) if target.parent else None
        if parent is not None and not (parent in self.nodes and self.nodes[parent].text):
            raise Inapplicable(f"parent not in force: {parent}")
        anchor = self.nodes.get(anchor_id)
        after = position is not None and bool(position.after)
        if anchor is None or not anchor.text:
            # The anchor was repealed before (lit. a¹ "after a)" when a) is gone): the new unit's own
            # number says where it goes among the siblings in force.
            anchor_id, after = self._place_by_number(parent, op.target)
            anchor = self.nodes[anchor_id] if anchor_id else None
        elif anchor.parent != parent:
            raise Inapplicable(f"anchor {anchor_id} is not a sibling of {op.target}")
        units = parse_fragment(self.act, target, op.text or "")
        for unit in units:
            self._ensure(unit)
            self._mark(unit.id, unit.text)
        if parent is None:
            return
        parent_node = self.nodes[parent]
        block = units[0].text
        if anchor is None or anchor_id is None:  # no sibling in force: the unit ends its parent
            self._set_text(parent, parent_node.text + "\n" + block)
            return
        span = self._locate(parent, anchor_id, anchor.text)
        if span is None:
            raise Inapplicable(f"{anchor_id} not found in the text of {parent}")
        start, end = span
        if after:
            new = parent_node.text[:end] + "\n" + block + parent_node.text[end:]
        else:
            new = parent_node.text[:start] + block + "\n" + parent_node.text[start:]
        self._set_text(parent, new)

    def _place_by_number(self, parent: str | None, target: str) -> tuple[str | None, bool]:
        """The sibling in force a new unit goes after (or, when it comes first, before)."""
        siblings = [
            s
            for s in (
                self._children(parent) if parent else [p for p, n in self.nodes.items() if n.parent is None]
            )
            if s != target
            and self.nodes[s].text
            and ProvisionId.parse(s).leaf.kind == ProvisionId.parse(target).leaf.kind
        ]
        before = [s for s in siblings if _sort_key(s) < _sort_key(target)]
        if before:
            return before[-1], True
        return (siblings[0], False) if siblings else (None, True)

    def _replace(self, node: Node, text: str) -> None:
        lines = [normalise(line) for line in text.splitlines() if normalise(line)]
        if (
            ProvisionId.parse(node.id).leaf.kind == "art"
            and len(lines) == 1
            and lines[0].startswith("Articolul")
        ):
            # Only the caption is given (`denumirea articolului va avea următorul cuprins`): keep the body.
            body = node.text.split("\n")[1:]
            units = parse_fragment(self.act, ProvisionId.parse(node.id), "\n".join([lines[0], *body]))
            node.heading = units[0].heading
            self._set_text(node.id, units[0].text)
            return
        units = parse_fragment(self.act, ProvisionId.parse(node.id), text)
        new_ids = {u.id for u in units}
        for pid in self._descendants(node.id):
            if pid not in new_ids:
                self._mark(pid, "")
        for unit in units[1:]:
            self._ensure(unit)
            self._mark(unit.id, unit.text)
        if units[0].heading is not None:
            node.heading = units[0].heading
        self._set_text(node.id, units[0].text)

    def _words(self, node: Node, find: str, replacement: str | None) -> None:
        if not find.strip():
            raise Inapplicable("no words to find")
        subtree = [node.id, *(pid for pid in self._descendants(node.id) if self.nodes[pid].text)]
        hits = [pid for pid in subtree if find_spans(self.nodes[pid].text, find)]
        deepest = [pid for pid in hits if not any(o != pid and o.startswith(pid + "/") for o in hits)]
        if not deepest:
            raise Inapplicable(f"words not found in {node.id}: „{find}”")
        for pid in sorted(deepest, key=lambda p: -p.count("/")):
            text = self.nodes[pid].text
            for start, end in reversed(find_spans(text, find)):
                text = text[:start] + (replacement or "") + text[end:]
            if replacement is None:
                text = _tidy(text)
            self._set_text(pid, text)

    def _append(self, node: Node, words: str) -> None:
        children = [c for c in self._children(node.id) if self.nodes[c].text]
        if children and node.text.endswith(self.nodes[children[-1]].text):
            raise Inapplicable(f"{node.id} ends with its sub-units: where to append is not clear")
        text = node.text.rstrip()
        words = words.strip()
        if text and text[-1] in ".;" and words[:1] in (",", ";"):
            new = text[:-1] + words + text[-1]  # „, în ambele cazuri ...” goes before the final full stop
        else:
            new = f"{text} {words}" if words[:1] not in (",", ";", ".") else text + words
        self._set_text(node.id, new)

    # ------------------------------------------------------------------ text plumbing
    def _set_text(self, pid: str, new: str) -> None:
        node = self.nodes[pid]
        old = node.text
        if old == new:
            return
        parent = node.parent
        span = self._locate(parent, pid, old) if parent and old else None
        self._mark(pid, new)
        if parent is None:
            return
        parent_text = self.nodes[parent].text
        if not old:
            raise Inapplicable(f"{pid} has no text in {parent} to change")
        if span is None:
            raise Inapplicable(f"{pid} not found in the text of {parent}")
        start, end = span
        if new:
            updated = parent_text[:start] + new + parent_text[end:]
        else:  # drop the block and the line break that joined it
            updated = parent_text[:start].rstrip("\n") + (
                "\n" if end < len(parent_text) and start > 0 else ""
            )
            updated += parent_text[end:].lstrip("\n")
        self._set_text(parent, updated)

    def _locate(self, parent: str | None, pid: str, text: str) -> tuple[int, int] | None:
        """Where `pid` (with text `text`) sits in its parent's text, scanning the siblings in order."""
        if parent is None:
            return None
        whole = self.nodes[parent].text
        cursor = 0
        for sibling in self._children(parent):
            block = text if sibling == pid else self.nodes[sibling].text
            if not block:
                continue
            span = find_block(whole, block, cursor)
            if sibling == pid:
                return span
            if span is not None:
                cursor = span[1]
        return None

    def _mark(self, pid: str, text: str) -> None:
        self.nodes[pid].text = text
        self._changed[pid] = text

    def _ensure(self, unit: Provision) -> None:
        if unit.id not in self.nodes:
            self.nodes[unit.id] = Node(unit.id, unit.parent_id, unit.heading, "")
        elif unit.heading is not None:
            self.nodes[unit.id].heading = unit.heading

    def _children(self, pid: str) -> list[str]:
        return sorted((c for c, n in self.nodes.items() if n.parent == pid), key=_sort_key)

    def _descendants(self, pid: str) -> list[str]:
        return [c for c in self.nodes if c.startswith(pid + "/")]


def parse_fragment(act: str, target: ProvisionId, text: str) -> list[Provision]:
    """The unit `target` and its sub-units, from the text a law gives for it."""
    lines = [normalise(line) for line in text.splitlines() if normalise(line)]
    if not lines:
        raise Inapplicable("no new text")
    if target.leaf.kind == "art":
        if not lines[0].startswith("Articolul"):
            raise Inapplicable(f"new text of {target} does not start with `Articolul`")
        rows = [Line(1, 1, 0.0, lines[0], True, 8.5)] + [Line(1, 1, 0.0, x, False, 8.5) for x in lines[1:]]
        parsed = parse_code(rows, act)
        if not parsed.provisions or parsed.provisions[0].id != str(target):
            found = parsed.provisions[0].id if parsed.provisions else "nothing"
            raise Inapplicable(f"new text of {target} is for {found}")
        if parsed.problems:
            raise Inapplicable("; ".join(parsed.problems))
        return parsed.provisions
    printed = _printed(target.leaf.kind, target.leaf.value)
    parser = _Parser()
    root = Unit(target.leaf.kind, printed, paragraphs=[[lines[0]]])
    parser.stack = [root]
    parser.paragraph = root.paragraphs[-1]
    parser.previous = lines[0]
    for line in lines[1:]:
        parser._body(line)
        parser.previous = line
    out: list[Provision] = []
    _flatten(root, target.parent, 0, act, out, set())
    return out


def _printed(kind: str, value: str) -> str:
    base, _, sup = value.partition("-")
    return base + sup.translate(str.maketrans("0123456789", SUP))


def _sort_key(pid: str) -> tuple:
    key = []
    for unit in ProvisionId.parse(pid).units:
        base, _, sup = unit.value.partition("-")
        number = ord(base) - ord("a") + 1 if unit.kind == "lit" else int(base)
        key.append((number, int(sup) if sup else 0))
    return tuple(key)


def _fold(text: str) -> tuple[str, list[int]]:
    """`text` with spellings folded and whitespace left out; and where each kept char came from.

    Whitespace is ignored altogether, because laws and the printed codes space citations differently
    (`alin. (1)` and `alin.(1)`).
    """
    out: list[str] = []
    where: list[int] = []
    for i, char in enumerate(text.translate(_FOLD)):
        if char.isspace():
            continue
        out.append(char)
        where.append(i)
    return "".join(out), where


def find_spans(text: str, words: str) -> list[tuple[int, int]]:
    """Every place `words` occur in `text`, ignoring spelling (î/â, ş/ș) and whitespace."""
    folded, where = _fold(text)
    needle, _ = _fold(words.strip())
    if not needle:
        return []
    spans = []
    start = folded.find(needle)
    while start >= 0:
        end = start + len(needle)
        spans.append((where[start], where[end - 1] + 1))
        start = folded.find(needle, end)
    return spans


def find_block(text: str, block: str, cursor: int = 0) -> tuple[int, int] | None:
    """`block` as whole lines of `text`, at or after `cursor`."""
    start = text.find(block, cursor)
    while start >= 0:
        end = start + len(block)
        if (start == 0 or text[start - 1] == "\n") and (end == len(text) or text[end] == "\n"):
            return start, end
        start = text.find(block, start + 1)
    return None


def _tidy(text: str) -> str:
    """After words are deleted: one space between words, none before punctuation."""
    lines = [re.sub(r" {2,}", " ", line) for line in text.split("\n")]
    return "\n".join(re.sub(r" +([,.;:)])", r"\1", line).strip() for line in lines)
