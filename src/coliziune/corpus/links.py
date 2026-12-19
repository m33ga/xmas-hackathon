"""Reference linking: citations such as `art.16 alin.(2)` resolved to provision ids of the same act.

Unit references are found with `coliziune.amendments.units` (the parser workstream 2 uses for amending
laws), then grouped into citations: `art.60 și 97`, `alin.(1) sau (2)`, `art.145 alin.(2) lit.b)`.
A citation that starts below article level (`alin.(1)`) is read within the citing article. A citation
followed by the name of another act (`din Codul de procedură penală`, `Legea nr. ...`) is external and
is not linked here. A target that does not exist is linked to its nearest existing ancestor when there
is one; otherwise it is reported as unresolved.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from coliziune.amendments.units import UNIT_REF_RE, UnitRef, apply_refs, find_act, find_unit_refs
from coliziune.contracts.ids import ProvisionId
from coliziune.corpus.parse import Provision
from coliziune.corpus.text import normalise

_GAP_RE = re.compile(r"^[\s,]*(?:sau|și|ori)?[\s,]*$")
_DEPTH = {"art": 0, "alin": 1, "pct": 2, "lit": 3}
_EXTERNAL_WINDOW = 70
"""How many characters after a citation may name the act it belongs to."""
_SUP_RANGE_RE = re.compile(r"(\d+)\s*[-–]\s*\1([⁰¹²³⁴⁵⁶⁷⁸⁹]+)")  # noqa: RUF001 (en dash as printed in laws)
_FROM_SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
_OWN_ACT_RE = re.compile(r"^\W*(?:din\s+)?(?:prezentul\s+cod|prezentului\s+cod)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Reference:
    from_provision: str
    to_provision: str
    citation: str


@dataclass
class LinkReport:
    references: list[Reference] = field(default_factory=list)
    external: list[str] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)


def link(provisions: Iterable[Provision], act: str, known: set[str] | None = None) -> LinkReport:
    """Every citation in the provisions' own text, resolved within `act`.

    Targets are looked up among `known` (by default the provisions given).
    """
    items = list(provisions)
    known = known if known is not None else {p.id for p in items}
    report = LinkReport()
    for provision in items:
        scope = ProvisionId.parse(provision.id)
        article = type(scope)(scope.act, scope.units[:1])
        text = "\n".join(normalise(row) for row in provision.own_text.splitlines())
        for chain in citations(text):
            citation = text[chain[0].start : chain[-1].end]
            after = text[chain[-1].end : chain[-1].end + _EXTERNAL_WINDOW]
            other = find_act(after)
            if other is not None and other != act and not _OWN_ACT_RE.match(after):
                report.external.append(f"{provision.id}: {citation} ({other})")
                continue
            base = None if chain[0].kind == "art" else article
            for target in _targets(base, act, chain):
                resolved = _existing(target, known)
                if resolved is None:
                    report.unresolved.append(f"{provision.id}: {citation} -> {target}")
                elif resolved != provision.id:
                    reference = Reference(provision.id, resolved, citation)
                    if reference not in report.references:
                        report.references.append(reference)
    return report


def unit_refs(text: str) -> list[UnitRef]:
    """Every unit reference in `text`. A range from a number to its superscripts (`art.260-260³`) is
    expanded here; any other reference that cannot be read is skipped rather than failing the text."""
    refs: list[UnitRef] = []
    for match in UNIT_REF_RE.finditer(text):
        try:
            found = find_unit_refs(match.group(0))
        except ValueError:
            found = _superscript_range(match.group(0))
        refs += [UnitRef(r.kind, r.values, match.start() + r.start, match.start() + r.end) for r in found]
    return refs


def _superscript_range(written: str) -> list[UnitRef]:
    match = _SUP_RANGE_RE.search(written)
    if match is None:
        return []
    base, last = match.group(1), int(match.group(2).translate(_FROM_SUP))
    kind = "art" if written.lower().startswith("art") else "alin"
    values = (base, *(f"{base}-{n}" for n in range(1, last + 1)))
    return [UnitRef(kind, values, 0, len(written))]  # type: ignore[arg-type]


def citations(text: str) -> list[list[UnitRef]]:
    """Unit references grouped into citations, each going from an outer unit to inner ones."""
    groups: list[list[UnitRef]] = []
    for ref in unit_refs(text):
        if groups:
            last = groups[-1][-1]
            gap = text[last.end : ref.start]
            if _DEPTH[ref.kind] > _DEPTH[last.kind] and _GAP_RE.match(gap):
                groups[-1].append(ref)
                continue
        groups.append([ref])
    return groups


def _targets(base: ProvisionId | None, act: str, chain: list[UnitRef]) -> list[str]:
    """Every provision a citation names. Inner units apply to the last value of a list only:
    `art.195, 196 alin.(4)` is art. 195 and art. 196 alin. (4)."""
    targets: list[str] = []
    for prefix in _paths(chain):
        pid = apply_refs(base, act, prefix)
        if pid is not None:
            targets.append(str(pid))
    return targets


def _paths(chain: list[UnitRef]) -> list[list[UnitRef]]:
    head, rest = chain[0], chain[1:]
    single = [UnitRef(head.kind, (value,), head.start, head.end) for value in head.values]
    if not rest:
        return [[ref] for ref in single]
    return [[ref] for ref in single[:-1]] + [[single[-1], *tail] for tail in _paths(rest)]


def _existing(target: str, known: set[str]) -> str | None:
    pid: ProvisionId | None = ProvisionId.parse(target)
    while pid is not None:
        if str(pid) in known:
            return str(pid)
        pid = pid.parent
    return None
