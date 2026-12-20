"""Broken references check (contract 6): new text that cites a provision which does not exist.

Citations are read with the amendment parser's unit references (`coliziune.amendments.units`, a pure
parser) and grouped the way the corpus links them (`corpus/links.py`): "art.60 și 97", "alin.(1) sau (2)",
"art.145 alin.(2) lit.b)". A citation that starts below article level ("alin. (7)") is read inside the
article of the changed unit. A citation followed by the name of another act ("din Codul de procedură
penală") is about that act and is not checked here. A cited unit exists when it is in force on the base
date and the change set does not repeal it, or when the change set inserts it or a unit around it.

Each finding cites what shows the reference is broken: for a repealed unit, its empty version in force on
the base date and its last version with text; for a unit the change set repeals, the version it removes;
for a unit that never existed, the closest unit around it in force. When none of these exists, the finding
cites the changed unit, or the closest unit around it, as in force on the base date.
"""

import re
from datetime import date

from coliziune.amendments.units import UNIT_REF_RE, UnitRef, apply_refs, find_act, find_unit_refs
from coliziune.contracts import ChangeSet, Finding, ProvisionId, ProvisionVersion
from coliziune.tools.store import Store, enclosing_ids

_GAP_RE = re.compile(r"^[\s,]*(?:sau|și|ori)?[\s,]*$")
_DEPTH = {"art": 0, "alin": 1, "pct": 2, "lit": 3}
_EXTERNAL_WINDOW = 70
"""How many characters after a citation may name the act it belongs to."""
_OWN_ACT_RE = re.compile(r"^\W*(?:din\s+)?(?:prezentul\s+cod|prezentului\s+cod)", re.IGNORECASE)


def broken_references(store: Store, change_set: ChangeSet, target: str, text: str) -> list[Finding]:
    """A finding for each provision that `text`, the new text of `target`, cites but that will not exist."""
    day = change_set.base_date
    pid = ProvisionId.parse(target)
    article = ProvisionId(pid.act, pid.units[:1])
    inserted = {op.target for op in change_set.ops if op.op == "insert"}
    repealed = {op.target for op in change_set.ops if op.op == "repeal"}

    findings: list[Finding] = []
    seen: set[str] = set()
    for chain in citations(text):
        written = text[chain[0].start : chain[-1].end]
        after = text[chain[-1].end : chain[-1].end + _EXTERNAL_WINDOW]
        other = find_act(after)
        if other is not None and other != pid.act and not _OWN_ACT_RE.match(after):
            continue
        base = None if chain[0].kind == "art" else article
        for cited in _targets(base, pid.act, chain):
            if cited in seen or cited == target or _exists(store, cited, day, inserted, repealed):
                continue
            seen.add(cited)
            findings.append(_finding(store, target, written, cited, day, cited in repealed))
    return findings


def citations(text: str) -> list[list[UnitRef]]:
    """Unit references grouped into citations, each going from an outer unit to inner ones."""
    groups: list[list[UnitRef]] = []
    for ref in _unit_refs(text):
        if groups:
            last = groups[-1][-1]
            if _DEPTH[ref.kind] > _DEPTH[last.kind] and _GAP_RE.match(text[last.end : ref.start]):
                groups[-1].append(ref)
                continue
        groups.append([ref])
    return groups


def _unit_refs(text: str) -> list[UnitRef]:
    refs: list[UnitRef] = []
    for match in UNIT_REF_RE.finditer(text):
        try:
            found = find_unit_refs(match.group(0))
        except ValueError:
            continue  # a reference the parser cannot read is not judged: nothing is guessed
        refs += [UnitRef(r.kind, r.values, match.start() + r.start, match.start() + r.end) for r in found]
    return refs


def _targets(base: ProvisionId | None, act: str, chain: list[UnitRef]) -> list[str]:
    """Every provision a citation names. Inner units apply to the last value of a list only:
    "art.195, 196 alin.(4)" is art. 195 and art. 196 alin. (4)."""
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


def _exists(store: Store, pid: str, day: date, inserted: set[str], repealed: set[str]) -> bool:
    """In force and not repealed, or inserted by the change set: a unit inside an inserted article is
    written in that article's text, so it exists too."""
    if inserted.intersection(enclosing_ids(pid)):
        return True
    if pid in repealed:
        return False
    version = store.version_at(pid, day)
    return version is not None and bool(version.text)


def _finding(store: Store, target: str, written: str, cited: str, day: date, repealed: bool) -> Finding:
    evidence, why = _evidence(store, cited, day, repealed)
    anchor = _nearest_in_force(store, target, day, include_self=True)
    citations = [version.version_id for version in evidence]
    if not citations and anchor is not None:
        citations = [anchor.version_id]
    return Finding(
        kind="broken_reference",
        severity="high",
        title="Trimitere la o prevedere care nu există",
        explanation=f"Textul nou trimite la „{written}”, adică la {_human(cited)}, {why}",
        target=target,
        citations=citations,
        source="check",
    )


def _evidence(store: Store, pid: str, day: date, repealed: bool) -> tuple[list[ProvisionVersion], str]:
    """The versions that show `pid` will not exist on `day`, and the reason, in Romanian."""
    current = store.version_at(pid, day)
    if repealed and current is not None and current.text:
        return [current], "prevedere pe care modificarea o abrogă."
    earlier = [v for v in store.history(pid) if v.valid_from <= day and v.text]
    last = earlier[-1] if earlier else None
    if current is not None or last is not None:
        evidence = [v for v in (current, last) if v is not None]
        since = current.valid_from if current is not None else last.valid_to  # type: ignore[union-attr]
        when = f" din {since.isoformat()}" if since else ""
        shown = f" Ultima redacție cu text este cea din {last.valid_from.isoformat()}." if last else ""
        return evidence, f"prevedere abrogată{when} pe care modificarea nu o reintroduce.{shown}"
    nearest = _nearest_in_force(store, pid, day)
    where = f" În vigoare este doar {_human(nearest.provision_id)}." if nearest else ""
    why = f"care nu există în versiunea în vigoare la {day.isoformat()} și nu este introdusă de modificare."
    return [nearest] if nearest else [], why + where


def _nearest_in_force(
    store: Store, pid: str, day: date, *, include_self: bool = False
) -> ProvisionVersion | None:
    """The closest unit around `pid` (or `pid` itself) in force on `day`; None when there is none."""
    for around in enclosing_ids(pid)[0 if include_self else 1 :]:
        version = store.version_at(around, day)
        if version is not None and version.text:
            return version
    return None


_WORDS = {"art": "art.", "alin": "alin.", "pct": "pct.", "lit": "lit."}


def _human(pid: str) -> str:
    """`md/cp/art-190-2/alin-1` as "art. 190^2 alin. (1)"."""
    parts = []
    for unit in ProvisionId.parse(pid).units:
        value = unit.value.replace("-", "^")
        parts.append(
            f"{_WORDS[unit.kind]} ({value})" if unit.kind == "alin" else f"{_WORDS[unit.kind]} {value}"
        )
    return " ".join(parts)
