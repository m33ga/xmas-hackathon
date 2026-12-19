"""Change set builder (contract 4): a bill's text to operations checked against the corpus.

The amendment parser turns the bill's wording into operations. Each operation is then resolved against
the consolidated corpus at the base date: an operation whose target, anchor or words cannot be found
moves to `unparsed` with its quote and the reason. Nothing is guessed.
"""

import logging
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from coliziune.amendments import ParseContext, parse
from coliziune.contracts import (
    AmendmentOp,
    BillOrigin,
    ChangeSet,
    ProvisionId,
    Unparsed,
    bill_change_set_id,
    numbered_act_id,
)

log = logging.getLogger(__name__)

BILL_ACT_TYPE = "proiect"
"""Act type of a bill as the source of its operations: `proiect-{year}-{registration number}`."""

_NEEDS_FIND: frozenset[str] = frozenset({"substitute", "delete_words"})
_WS_RE = re.compile(r"\s+")
_SPELLING_FOLD = str.maketrans("âÂ", "îÎ")


@dataclass(frozen=True, slots=True)
class BillText:
    """What the builder needs from a bill: its identity and the extracted text of its best document."""

    bill_id: UUID
    registration_number: int
    registered_on: date
    title: str
    purpose: str | None
    text: str


class Corpus(Protocol):
    """Read access to the consolidated corpus."""

    def has_act(self, act_id: str) -> bool:
        """True when the act has provisions in the corpus (it is consolidated)."""
        ...

    def version_at(self, provision_id: str, on: date) -> tuple[date, str] | None:
        """`(valid_from, text)` of the version in force on `on`, or None. Text is empty when repealed."""
        ...


class InMemoryCorpus:
    """A corpus held in a dict, for tests: provision id -> list of `(valid_from, valid_to, text)`."""

    def __init__(self, versions: dict[str, list[tuple[date, date | None, str]]] | None = None) -> None:
        self._versions: dict[str, list[tuple[date, date | None, str]]] = {}
        for provision, rows in (versions or {}).items():
            for valid_from, valid_to, text in rows:
                self.add(provision, text, valid_from, valid_to)

    def add(self, provision: str, text: str, valid_from: date, valid_to: date | None = None) -> None:
        pid = str(ProvisionId.parse(provision))
        self._versions.setdefault(pid, []).append((valid_from, valid_to, text))

    def has_act(self, act_id: str) -> bool:
        return any(ProvisionId.parse(pid).act == act_id for pid in self._versions)

    def version_at(self, provision_id: str, on: date) -> tuple[date, str] | None:
        for valid_from, valid_to, text in self._versions.get(provision_id, []):
            if valid_from <= on and (valid_to is None or valid_to > on):
                return valid_from, text
        return None


class PostgresCorpus:
    """The corpus in the `provision` and `provision_version` tables."""

    def __init__(self, conn: psycopg.Connection) -> None:
        self._conn = conn

    def has_act(self, act_id: str) -> bool:
        row = self._conn.execute(
            "select exists (select 1 from provision where act_id = %s)", (act_id,)
        ).fetchone()
        return bool(row and row[0])

    def version_at(self, provision_id: str, on: date) -> tuple[date, str] | None:
        row = self._conn.execute(
            "select valid_from, text from provision_version"
            " where provision_id = %s and valid_from <= %s and (valid_to is null or valid_to > %s)"
            " order by valid_from desc limit 1",
            (provision_id, on, on),
        ).fetchone()
        return (row[0], row[1]) if row else None


def bill_source_act(registration_number: int, registered_on: date) -> str:
    """The act id a bill's operations name as their source: `proiect-{year}-{registration number}`."""
    return numbered_act_id(BILL_ACT_TYPE, registered_on.year, registration_number)


def build_change_set(
    bill: BillText, corpus: Corpus, base_date: date, previous: ChangeSet | None
) -> ChangeSet | None:
    """Build the bill's change set at `base_date`.

    Returns revision 1 when there is no `previous`, None when nothing differs from `previous` (ops,
    unparsed, title, purpose; the base date alone is no reason for a new revision), and the next
    revision otherwise.
    """
    change_set_id = bill_change_set_id(bill.registration_number, bill.registered_on.year)
    if previous is not None and previous.id != change_set_id:
        raise ValueError(f"previous change set {previous.id!r} is not {change_set_id!r}")

    context = ParseContext(source_act=bill_source_act(bill.registration_number, bill.registered_on))
    parsed = parse(bill.text, context)
    ops, rejected = resolve_ops(parsed.ops, corpus, base_date)

    change_set = ChangeSet(
        id=change_set_id,
        revision=1 if previous is None else previous.revision + 1,
        status="reviewable" if ops else "not_reviewable",
        title=bill.title,
        origin=BillOrigin(bill_id=bill.bill_id),
        base_date=base_date,
        purpose=bill.purpose,
        ops=ops,
        unparsed=[*parsed.unparsed, *rejected],
    )
    if previous is not None and _content(previous) == _content(change_set):
        log.info("change set %s unchanged at revision %d", change_set_id, previous.revision)
        return None
    log.info(
        "change set %s revision %d: %d ops, %d unparsed",
        change_set_id,
        change_set.revision,
        len(change_set.ops),
        len(change_set.unparsed),
    )
    return change_set


def resolve_ops(
    ops: list[AmendmentOp], corpus: Corpus, base_date: date
) -> tuple[list[AmendmentOp], list[Unparsed]]:
    """Split `ops` into those that apply to the corpus at `base_date` and those that do not.

    Units inserted by an earlier op of the same list count as existing anchors and targets.
    """
    resolved: list[AmendmentOp] = []
    rejected: list[Unparsed] = []
    inserted: set[str] = set()
    for op in ops:
        reason = _problem(op, corpus, base_date, inserted)
        if reason is not None:
            rejected.append(Unparsed(quote=_quote(op), reason=reason))
            continue
        if op.op == "insert":
            inserted.add(op.target)
        resolved.append(op)
    return resolved, rejected


def _problem(op: AmendmentOp, corpus: Corpus, on: date, inserted: set[str]) -> str | None:
    """Why `op` cannot apply to the corpus on `on`, or None when it can."""
    act = ProvisionId.parse(op.target).act
    if not corpus.has_act(act):
        return f"act not consolidated: {act}"
    if op.op == "insert":
        return _insert_problem(op, corpus, on, inserted)
    if op.target in inserted and op.op not in _NEEDS_FIND:
        return None
    text = _text_in_force(corpus, op.target, on)
    if text is None:
        return f"target not in force on {on.isoformat()}: {op.target}"
    if op.op in _NEEDS_FIND and _squash(op.find or "") not in _squash(text):
        return f"words not found in {op.target}: „{op.find}”"
    return None


def _insert_problem(op: AmendmentOp, corpus: Corpus, on: date, inserted: set[str]) -> str | None:
    if op.target in inserted or _text_in_force(corpus, op.target, on) is not None:
        return f"target already exists on {on.isoformat()}: {op.target}"
    position = op.position
    anchor = (position.after or position.before) if position is not None else None
    if anchor is None:
        return "insert without a position"
    if anchor in inserted or _text_in_force(corpus, anchor, on) is not None:
        return None
    return f"anchor not in force on {on.isoformat()}: {anchor}"


def _text_in_force(corpus: Corpus, provision: str, on: date) -> str | None:
    """The non-empty text in force on `on`, or None when the unit is missing or repealed."""
    version = corpus.version_at(provision, on)
    if version is None or not version[1].strip():
        return None
    return version[1]


def _squash(text: str) -> str:
    """Text as compared when looking for words: one space between words, and the two spellings of the
    same sound folded together (â as î, as `ro_fold` does in the database), so a bill that writes "până"
    finds "pînă" in a provision printed before 1993."""
    return _WS_RE.sub(" ", text).strip().translate(_SPELLING_FOLD)


def _quote(op: AmendmentOp) -> str:
    return op.source.quote if op.source is not None else f"{op.op} {op.target}"


def _content(change_set: ChangeSet) -> dict[str, Any]:
    """What makes two revisions different: the base date and revision number do not."""
    return change_set.model_dump(mode="json", include={"title", "purpose", "ops", "unparsed"})


def save_change_set(conn: psycopg.Connection, change_set: ChangeSet) -> None:
    """Insert one revision into `change_set`. The caller commits."""
    bill_id = change_set.origin.bill_id if isinstance(change_set.origin, BillOrigin) else None
    conn.execute(
        "insert into change_set (id, revision, bill_id, body, created_at) values (%s, %s, %s, %s, now())",
        (change_set.id, change_set.revision, bill_id, Jsonb(change_set.model_dump(mode="json"))),
    )
    log.info("saved change set %s revision %d", change_set.id, change_set.revision)


def latest_change_set(conn: psycopg.Connection, change_set_id: str) -> ChangeSet | None:
    """The highest revision stored for `change_set_id`, or None."""
    row = conn.execute(
        "select body from change_set where id = %s order by revision desc limit 1", (change_set_id,)
    ).fetchone()
    return ChangeSet.model_validate(row[0]) if row else None
