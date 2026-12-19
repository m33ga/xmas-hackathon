"""Operations to amendment wording (contract 4a): `render(change_set)`, the inverse of `parse`.

Operations are grouped by act into articles (`Art. I.` naming the act, then `se modifică după cum
urmează:`), one numbered point per instruction, written with the standard formulas the parser reads.
Neighbouring operations that do the same thing to sibling units share one point
(`alineatele (2) și (3) se abrogă`).
"""

from dataclasses import dataclass

from coliziune.amendments.units import previous_sibling, written
from coliziune.contracts import ACT_CODES, AmendmentOp, ChangeSet
from coliziune.contracts.acts import NUMBERED_ACT_RE
from coliziune.contracts.ids import ProvisionId, Unit, UnitKind

_DASH = "\u2013"

_NUMBERED_TITLES = {"lege": "Legea", "hp": "Hotărârea Parlamentului", "hg": "Hotărârea Guvernului"}

_SINGULAR: dict[UnitKind, str] = {"art": "articolul", "alin": "alineatul", "lit": "litera", "pct": "punctul"}
_PLURAL: dict[UnitKind, str] = {
    "art": "articolele",
    "alin": "alineatele",
    "lit": "literele",
    "pct": "punctele",
}


@dataclass(frozen=True, slots=True)
class _Group:
    """Operations written as one point: one op, or the same op on sibling units."""

    ops: list[AmendmentOp]

    @property
    def first(self) -> AmendmentOp:
        return self.ops[0]

    @property
    def ids(self) -> list[ProvisionId]:
        return [ProvisionId.parse(op.target) for op in self.ops]


def render(change_set: ChangeSet) -> str:
    """The operations of `change_set` as amending text in the official form."""
    by_act: dict[str, list[AmendmentOp]] = {}
    for op in change_set.ops:
        by_act.setdefault(ProvisionId.parse(op.target).act, []).append(op)
    articles = [_article(index, act, ops) for index, (act, ops) in enumerate(by_act.items(), start=1)]
    return "\n\n".join(articles) + "\n"


def act_title(act: str) -> str:
    """How an act is named in amending text: `Codul penal`, `Legea nr. 121/2007`."""
    if act in ACT_CODES:
        return ACT_CODES[act]
    match = NUMBERED_ACT_RE.fullmatch(act)
    if match is None:
        raise ValueError(f"unknown act: {act!r}")
    kind = _NUMBERED_TITLES.get(match["type"], match["type"])
    return f"{kind} nr. {match['number']}/{match['year']}"


def _article(index: int, act: str, ops: list[AmendmentOp]) -> str:
    lines = [f"Art. {_roman(index)}. {_DASH} {act_title(act)} se modifică după cum urmează:"]
    for number, group in enumerate(_groups(ops), start=1):
        lines.append(f"{number}. {_instruction(group)}")
    return "\n".join(lines)


def _groups(ops: list[AmendmentOp]) -> list[_Group]:
    groups: list[_Group] = []
    for op in ops:
        if groups and _joins(groups[-1], op):
            groups[-1].ops.append(op)
        else:
            groups.append(_Group([op]))
    return groups


def _joins(group: _Group, op: AmendmentOp) -> bool:
    """True when `op` can be written in the same point as `group`."""
    last = group.ops[-1]
    if op.op != last.op or op.op == "replace":
        return False
    pid, last_pid = ProvisionId.parse(op.target), ProvisionId.parse(last.target)
    if pid.parent != last_pid.parent or pid.leaf.kind != last_pid.leaf.kind:
        return False
    if op.op == "insert":
        # A run of new units, each after the one before, under a parent that the formula can name.
        first = ProvisionId.parse(group.first.target)
        return (
            first.parent is not None
            and _default_anchor(first) == group.first.position.after  # type: ignore[union-attr]
            and op.position is not None
            and op.position.after == last.target
        )
    return (op.find, op.text) == (last.find, last.text)


def _instruction(group: _Group) -> str:
    op = group.first
    match op.op:
        case "replace":
            return f"{_capitalised(_where(group.ids[0]))} va avea următorul cuprins:\n{_quoted(op.text)}."
        case "repeal":
            return f"{_capitalised(_where_all(group.ids))} se abrogă."
        case "substitute":
            return f"{_in(group.ids)}, cuvintele „{op.find}” se substituie cu cuvintele „{op.text}”."
        case "delete_words":
            return f"{_in(group.ids)}, cuvintele „{op.find}” se exclud."
        case "append_words":
            return f"{_capitalised(_where_all(group.ids))} se completează cu cuvintele „{op.text}”."
        case "insert":
            return _insert(group)
    raise ValueError(f"unknown op: {op.op!r}")


def _insert(group: _Group) -> str:
    ids = group.ids
    first, op = ids[0], group.first
    assert op.position is not None
    kind = first.leaf.kind
    new_units = _refs(kind, [pid.leaf.value for pid in ids])
    texts = "\n".join(_with_marker(pid.leaf, o.text or "") for pid, o in zip(ids, group.ops, strict=True))
    content = f"cu următorul cuprins:\n„{texts}”."
    anchor = op.position.after or op.position.before
    assert anchor is not None
    anchor_pid = ProvisionId.parse(anchor)
    if anchor_pid.parent != first.parent:
        raise ValueError(f"cannot render insert of {op.target} next to {anchor}: they are not siblings")
    if op.position.after is not None and first.parent is not None and _default_anchor(first) == anchor:
        return f"{_capitalised(_path(first.parent))} se completează cu {new_units} {content}"
    word = "După" if op.position.after is not None else "Înainte de"
    lead = f"La {_path(first.parent)}, {word.lower()}" if first.parent is not None else word
    return f"{lead} {_path(anchor_pid, skip=first.parent)} se introduce {new_units} {content}"


def _default_anchor(pid: ProvisionId) -> str | None:
    """The unit a new unit follows by its numbering: art. 190¹ follows art. 190."""
    previous = previous_sibling(pid.leaf.value)
    if previous is None:
        return None
    sibling = Unit(pid.leaf.kind, previous)
    return str(ProvisionId(pid.act, (*pid.units[:-1], sibling)))


def _where(pid: ProvisionId) -> str:
    """`articolul 63`, or `la articolul 284, alineatul (3)` for a unit inside an article."""
    return _where_all([pid])


def _where_all(ids: list[ProvisionId]) -> str:
    first = ids[0]
    leaf = _refs(first.leaf.kind, [pid.leaf.value for pid in ids])
    if first.parent is None:
        return leaf
    return f"la {_path(first.parent)}, {leaf}"


def _in(ids: list[ProvisionId]) -> str:
    """`La articolul 334 alineatele (2) și (3)`: the units a change of words applies to."""
    first = ids[0]
    leaf = _refs(first.leaf.kind, [pid.leaf.value for pid in ids])
    return f"La {_path(first.parent)} {leaf}" if first.parent is not None else f"La {leaf}"


def _path(pid: ProvisionId, skip: ProvisionId | None = None) -> str:
    """`articolul 243 alineatul (3) litera a)`; units of `skip` (an enclosing unit) are left out."""
    units = pid.units[len(skip.units) :] if skip is not None else pid.units
    return " ".join(_refs(unit.kind, [unit.value]) for unit in units)


def _refs(kind: UnitKind, values: list[str]) -> str:
    """`alineatul (2)`, `alineatele (2) și (3)`, `literele a), b) și c)`."""
    shown = [written(kind, value) for value in values]
    if len(shown) == 1:
        return f"{_SINGULAR[kind]} {shown[0]}"
    return f"{_PLURAL[kind]} {', '.join(shown[:-1])} și {shown[-1]}"


def _with_marker(leaf: Unit, text: str) -> str:
    """New text starts with its unit's marker (`(2¹)`, `Articolul 190¹.`); added when missing."""
    marker = (
        f"Articolul {written('art', leaf.value)}." if leaf.kind == "art" else written(leaf.kind, leaf.value)
    )
    return text if text.startswith(marker) else f"{marker} {text}"


def _quoted(text: str | None) -> str:
    return f"„{text or ''}”"


def _capitalised(text: str) -> str:
    return text[:1].upper() + text[1:]


def _roman(number: int) -> str:
    numerals = [
        (100, "C"),
        (90, "XC"),
        (50, "L"),
        (40, "XL"),
        (10, "X"),
        (9, "IX"),
        (5, "V"),
        (4, "IV"),
        (1, "I"),
    ]
    result = ""
    for value, numeral in numerals:
        count, number = divmod(number, value)
        result += numeral * count
    return result
