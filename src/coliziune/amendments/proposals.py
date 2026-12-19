"""Proposal edits to operations (contract 4a): `from_edits(draft, current)`.

A manual proposal names whole units: `edit` becomes `replace`, `insert` becomes `insert`, `repeal` becomes
`repeal`. Every edit is checked against the corpus at the draft's base date through `CurrentText`, so this
module stays pure: the caller passes an implementation backed by the database, tests pass `InMemoryText`.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Literal, NamedTuple, Protocol

from coliziune.contracts import AmendmentOp, EditProvision, InsertProvision, ProposalDraft, RepealProvision
from coliziune.contracts.ids import version_id


class TextVersion(NamedTuple):
    """One version of a provision: the date it is valid from and its text."""

    valid_from: date
    text: str


class CurrentText(Protocol):
    """Read access to provision versions, as much as `from_edits` needs."""

    def version_at(self, provision_id: str, on: date) -> TextVersion | None:
        """The version in force on `on`, or None when the provision does not exist (or is repealed) then."""
        ...

    def latest(self, provision_id: str) -> TextVersion | None:
        """The newest version of the provision, or None when it has never existed."""
        ...


class InMemoryText:
    """`CurrentText` over a dict, for tests and for callers that already hold the versions."""

    def __init__(self, versions: Iterable[tuple[str, date, str]] = ()) -> None:
        self._versions: dict[str, list[TextVersion]] = {}
        for provision_id, valid_from, text in versions:
            self.add(provision_id, valid_from, text)

    def add(self, provision_id: str, valid_from: date, text: str) -> None:
        """Record a version of `provision_id` valid from `valid_from`."""
        versions = self._versions.setdefault(provision_id, [])
        versions.append(TextVersion(valid_from, text))
        versions.sort()

    def version_at(self, provision_id: str, on: date) -> TextVersion | None:
        in_force = [v for v in self._versions.get(provision_id, []) if v.valid_from <= on]
        return in_force[-1] if in_force else None

    def latest(self, provision_id: str) -> TextVersion | None:
        versions = self._versions.get(provision_id)
        return versions[-1] if versions else None


RejectionKind = Literal["stale", "missing", "exists", "anchor_missing"]


@dataclass(frozen=True, slots=True)
class Rejection:
    """Why one edit was refused.

    `stale`: the target has a version newer than the base date; `current_version` and `current_text` hold
    it. `missing`: an edit or repeal of a unit that does not exist at the base date. `exists`: an insert of
    a unit that already exists. `anchor_missing`: an insert placed after or before a unit that does not exist.
    """

    target: str
    kind: RejectionKind
    reason: str
    current_version: str | None = None
    current_text: str | None = None


class EditsRejected(ValueError):
    """One or more edits of a draft cannot become operations."""

    def __init__(self, rejections: list[Rejection]) -> None:
        self.rejections = rejections
        super().__init__("; ".join(f"{r.target}: {r.reason}" for r in rejections))


class StaleEdits(EditsRejected):
    """At least one edit targets a unit changed after the base date; `stale` carries the current texts."""

    @property
    def stale(self) -> list[Rejection]:
        return [r for r in self.rejections if r.kind == "stale"]


def from_edits(draft: ProposalDraft, current: CurrentText) -> list[AmendmentOp]:
    """The operations of a proposal draft, checked against the text in force at `draft.base_date`.

    Raises `StaleEdits` when any target changed after the base date, `EditsRejected` for other problems.
    All problems of the draft are reported at once.
    """
    ops: list[AmendmentOp] = []
    rejections: list[Rejection] = []
    inserted: set[str] = set()
    for edit in draft.edits:
        rejection = _check(edit, draft.base_date, current, inserted)
        if rejection is not None:
            rejections.append(rejection)
            continue
        ops.append(_to_op(edit))
        if isinstance(edit, InsertProvision):
            inserted.add(edit.target)
    if any(r.kind == "stale" for r in rejections):
        raise StaleEdits(rejections)
    if rejections:
        raise EditsRejected(rejections)
    return ops


def _check(
    edit: EditProvision | InsertProvision | RepealProvision,
    base_date: date,
    current: CurrentText,
    inserted: set[str],
) -> Rejection | None:
    latest = current.latest(edit.target)
    if latest is not None and latest.valid_from > base_date:
        return Rejection(
            target=edit.target,
            kind="stale",
            reason=f"changed on {latest.valid_from.isoformat()}, after the base date {base_date.isoformat()}",
            current_version=version_id(edit.target, latest.valid_from),
            current_text=latest.text,
        )
    exists = current.version_at(edit.target, base_date) is not None
    if not isinstance(edit, InsertProvision):
        if exists:
            return None
        return Rejection(edit.target, "missing", f"does not exist on {base_date.isoformat()}")
    if exists or edit.target in inserted:
        return Rejection(edit.target, "exists", "already exists; use an edit instead")
    anchor = edit.position.after or edit.position.before
    assert anchor is not None  # Position has exactly one of after and before
    if anchor not in inserted and current.version_at(anchor, base_date) is None:
        return Rejection(edit.target, "anchor_missing", f"placed next to {anchor}, which does not exist")
    return None


def _to_op(edit: EditProvision | InsertProvision | RepealProvision) -> AmendmentOp:
    if isinstance(edit, EditProvision):
        return AmendmentOp(target=edit.target, op="replace", text=edit.text, confidence="rule")
    if isinstance(edit, InsertProvision):
        return AmendmentOp(
            target=edit.target, op="insert", text=edit.text, position=edit.position, confidence="rule"
        )
    return AmendmentOp(target=edit.target, op="repeal", confidence="rule")
