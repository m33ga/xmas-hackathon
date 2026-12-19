"""`run_checks` (contract 5): the deterministic checks of contract 6 on one stored change set.

For every unit whose text the change set modifies or inserts, the new text is checked for references to
provisions that will not exist. For a unit that existed, the text in force on the base date is also compared
with the new text by the offence category (art. 16) and limitation period (art. 60) checks. A unit whose
ops cannot be applied is left out: nothing is guessed.
"""

from coliziune.contracts import Finding
from coliziune.tools.changes import apply_ops, get_change_set, ops_on
from coliziune.tools.checks.category import category_change, limitation_change
from coliziune.tools.checks.references import broken_references
from coliziune.tools.store import Store

ART_16 = "md/cp/art-16"
ART_60 = "md/cp/art-60"
TEXT_OPS = frozenset({"replace", "substitute", "delete_words", "append_words"})
"""Operations that change the text of a unit that exists."""


def run_checks(store: Store, change_set_id: str) -> list[Finding]:
    """Findings of the rule-based checks on the latest revision of the change set, in the order of its ops."""
    change_set = get_change_set(store, change_set_id)
    day = change_set.base_date
    art16 = store.version_at(ART_16, day)
    art60 = store.version_at(ART_60, day)
    targets = dict.fromkeys(op.target for op in change_set.ops if op.op in TEXT_OPS | {"insert"})

    findings: list[Finding] = []
    for target in targets:
        before = store.version_at(target, day)
        before_text = before.text if before is not None and before.text else None
        try:
            after = apply_ops(before_text, ops_on(change_set, target))
        except ValueError:
            continue
        if not after:
            continue
        findings += broken_references(store, change_set, target, after)
        if before is None or before_text is None:
            continue
        if art16 is not None and (finding := category_change(before, after, art16)):
            findings.append(finding)
        if art60 is not None and (finding := limitation_change(before, after, art60)):
            findings.append(finding)
    return findings
