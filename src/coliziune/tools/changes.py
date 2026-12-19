"""`get_change_set` and `apply_change_set` (contract 5): a stored change set, and its effect on one target.

`apply_ops` applies amendment operations (contract 3) to the text of one unit. Nothing is guessed: words
to substitute or delete that are not in the text raise `ValueError` instead of being skipped.
"""

import re

from coliziune.contracts import DEFAULT_MAX_CHARS, AmendmentOp, ApplyResult, ChangeSet, ProvisionId
from coliziune.tools.errors import ChangeSetNotFound
from coliziune.tools.store import Store
from coliziune.tools.text import trim

_SPACES_RE = re.compile(r"[ \t]{2,}")


def get_change_set(store: Store, change_set_id: str, revision: int | None = None) -> ChangeSet:
    """The stored change set: the given revision, or the latest one."""
    change_set = store.change_set(change_set_id, revision)
    if change_set is None:
        which = f" revision {revision}" if revision is not None else ""
        raise ChangeSetNotFound(f"no change set {change_set_id}{which}")
    return change_set


def apply_change_set(
    store: Store, change_set_id: str, provision_id: str, max_chars: int = DEFAULT_MAX_CHARS
) -> ApplyResult:
    """One target's text in force on the change set's base date, and after its ops are applied.

    `before` is None for a unit that does not exist yet (an insert); `after` is empty for a repeal.
    """
    change_set = get_change_set(store, change_set_id)
    target = str(ProvisionId.parse(provision_id))
    version = store.version_at(target, change_set.base_date)
    before = version.text if version is not None else None
    after = apply_ops(before, ops_on(change_set, target))
    before_text, before_cut = trim(before, max_chars) if before is not None else (None, False)
    after_text, after_cut = trim(after, max_chars) if after is not None else (None, False)
    return ApplyResult(before=before_text, after=after_text, truncated=before_cut or after_cut)


def ops_on(change_set: ChangeSet, target: str) -> list[AmendmentOp]:
    """The change set's operations on one target, in order."""
    return [op for op in change_set.ops if op.target == target]


def apply_ops(text: str | None, ops: list[AmendmentOp]) -> str | None:
    """The text of one unit after the operations, in order. None stays None while nothing creates it."""
    for op in ops:
        text = _apply(text, op)
    return text


def _apply(text: str | None, op: AmendmentOp) -> str | None:
    if op.op in ("replace", "insert"):
        return op.text
    if op.op == "repeal":
        return ""
    if text is None:
        raise ValueError(f"{op.target} does not exist, so {op.op} has nothing to change")
    if op.op == "append_words":
        return _append(text, op.text or "")
    find = op.find or ""
    if find not in text:
        raise ValueError(f"{op.op}: the words {find!r} are not in {op.target}")
    if op.op == "substitute":
        return text.replace(find, op.text or "")
    return _SPACES_RE.sub(" ", text.replace(find, "")).replace(" ,", ",").replace(" .", ".")


def _append(text: str, addition: str) -> str:
    """Words added at the end of a unit, before its final period: ", iar persoana juridică ..."."""
    addition = addition.strip()
    base = text.rstrip()
    had_period = base.endswith(".")
    if had_period:
        base = base[:-1]
    joined = base + ("" if addition.startswith((",", ";", ".")) else " ") + addition
    if had_period and not joined.endswith("."):
        joined += "."
    return joined
