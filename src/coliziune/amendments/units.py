"""Unit references and act names as written in amending laws.

"articolul 134²¹", "alineatele (4) și (5)", "literele c)-g)", "Codul penal", "Legea nr. 100/2017".
Values are returned in id form (`134-21`, `4`, `c`) through `coliziune.contracts.ids`.
"""

import re
from dataclasses import dataclass

from coliziune.contracts import ACT_CODES, numbered_act_id
from coliziune.contracts.ids import ProvisionId, Unit, UnitKind, normalize_unit_value

SUPERSCRIPTS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
_TO_SUPERSCRIPT = str.maketrans("0123456789", SUPERSCRIPTS)
NUM = rf"\d+[{SUPERSCRIPTS}]*"
LETTER = rf"[a-z][{SUPERSCRIPTS}]*"
_SEP = r"\s*(?:,|și|-|\u2013)\s*"

_VALUE: dict[UnitKind, str] = {
    "art": NUM,
    "alin": rf"\({NUM}\)",
    "lit": rf"{LETTER}\)",
    "pct": rf"{NUM}\)?",
}
_WORDS: dict[UnitKind, str] = {
    "art": r"articolele|articolului|articolul|art\.",
    "alin": r"alineatele|alineatului|alineatul|alin\.",
    "lit": r"literele|literei|litera|lit\.",
    "pct": r"punctele|punctului|punctul|pct\.",
}
UNIT_REF_RE = re.compile(
    "|".join(
        rf"\b(?:{_WORDS[kind]})\s*(?P<{kind}>{_VALUE[kind]}(?:{_SEP}{_VALUE[kind]})*)(?![\w{SUPERSCRIPTS}])"
        for kind in _VALUE
    ),
    re.IGNORECASE,
)
"""One unit reference with one or more values, for example `alineatele (4) și (5)`."""


@dataclass(frozen=True, slots=True)
class UnitRef:
    """A reference found in an instruction: a unit kind and its values in id form."""

    kind: UnitKind
    values: tuple[str, ...]
    start: int
    end: int


def find_unit_refs(text: str) -> list[UnitRef]:
    """Every unit reference in `text`, in order. Ranges such as `73¹-73⁵` are expanded."""
    refs = []
    for match in UNIT_REF_RE.finditer(text):
        kind = next(k for k in _VALUE if match.group(k) is not None)
        refs.append(UnitRef(kind, tuple(_expand(kind, match.group(kind))), match.start(), match.end()))  # type: ignore[arg-type]
    return refs


def _expand(kind: UnitKind, raw: str) -> list[str]:
    values: list[str] = []
    for chunk in re.split(r"\s*(?:,|și)\s*", raw.strip()):
        bounds = re.split(r"\s*[-\u2013]\s*", chunk)
        if len(bounds) == 1:
            values.append(normalize_unit_value(kind, bounds[0]))
            continue
        values.extend(_range(kind, *(normalize_unit_value(kind, b) for b in bounds)))
    return values


def _range(kind: UnitKind, first: str, last: str, *rest: str) -> list[str]:
    if rest:
        raise ValueError(f"unexpected range: {first}-{last}-{'-'.join(rest)}")
    a_base, _, a_sup = first.partition("-")
    b_base, _, b_sup = last.partition("-")
    if a_base == b_base and a_sup and b_sup:
        return [f"{a_base}-{n}" for n in range(int(a_sup), int(b_sup) + 1)]
    if a_sup or b_sup:
        raise ValueError(f"cannot expand range {first}-{last}")
    if kind == "lit":
        return [chr(c) for c in range(ord(a_base), ord(b_base) + 1)]
    return [str(n) for n in range(int(a_base), int(b_base) + 1)]


def written(kind: UnitKind, value: str) -> str:
    """The value as printed in a law: `190-1` -> `190¹`, alin `2-1` -> `(2¹)`, lit `a-1` -> `a¹)`."""
    base, _, sup = value.partition("-")
    text = base + sup.translate(_TO_SUPERSCRIPT)
    return {"art": text, "alin": f"({text})", "lit": f"{text})", "pct": f"{text})"}[kind]


def previous_sibling(value: str) -> str | None:
    """The unit a new unit follows by its numbering, or None for a first unit.

    `190-1` follows `190`, `190-2` follows `190-1`, `6` follows `5`, `b` follows `a`.
    """
    base, _, sup = value.partition("-")
    if sup:
        return base if sup == "1" else f"{base}-{int(sup) - 1}"
    if base.isdigit():
        return str(int(base) - 1) if int(base) > 1 else None
    return chr(ord(base) - 1) if base > "a" else None


def apply_refs(scope: ProvisionId | None, act: str, refs: list[UnitRef]) -> ProvisionId | None:
    """Narrow `scope` by single-valued references.

    `articolul` starts again from the act; a kind already in the scope replaces that level.
    """
    units: list[Unit] = list(scope.units) if scope is not None else []
    for ref in refs:
        if len(ref.values) != 1:
            raise ValueError(f"expected one {ref.kind}, got {len(ref.values)}")
        if ref.kind == "art":
            units = []
        kinds = [u.kind for u in units]
        if ref.kind in kinds:
            units = units[: kinds.index(ref.kind)]
        units.append(Unit(ref.kind, ref.values[0]))
    return ProvisionId(act, tuple(units)) if units else None


_CODE_NAMES: list[tuple[re.Pattern[str], str]] = sorted(
    (
        (re.compile(re.escape(title).replace(r"\ ", r"\s+"), re.IGNORECASE), code)
        for code, title in ACT_CODES.items()
    ),
    key=lambda pair: -len(pair[0].pattern),
)
_LAW_RE = re.compile(
    r"\bLeg(?:ea|ii)\b(?:(?!\b(?:se|va|vor)\b)[^;:„”\n]){0,250}?\bnr\.\s*(\d+)\s*/\s*(\d{4})"
    r"|\bLeg(?:ea|ii)\s+(\d+)\s*/\s*(\d{4})",
    re.IGNORECASE,
)
"""`Legea nr. 100/2017`, `Legea 121/2007`, or with its title first: `Legea apiculturii nr. 70/2006`."""
_OTHER_CODE_RE = re.compile(r"\bCod(?:ul|ului)\s+[a-zăâîșț ]+?(?=\s+(?:al|din|nr\.)|[,(])", re.IGNORECASE)


def find_act(text: str) -> str | None:
    """The act named first in `text`: a known code (`cp`) or a law (`lege-2017-100`)."""
    found: list[tuple[int, str]] = []
    for pattern, code in _CODE_NAMES:
        if match := pattern.search(text):
            found.append((match.start(), code))
    if match := _LAW_RE.search(text):
        number, year = (match[1], match[2]) if match[1] else (match[3], match[4])
        found.append((match.start(), numbered_act_id("lege", int(year), number)))
    return min(found)[1] if found else None


def unknown_code(text: str) -> str | None:
    """The name of a code that is not in the act codes table, for the reason of an unparsed entry."""
    match = _OTHER_CODE_RE.search(text)
    return match.group().strip() if match else None
