"""`run_checks` (contract 5): the deterministic checks of contract 6 on one stored change set.

For every unit whose text the change set modifies, the text in force on the base date is compared with the
text after the ops, by the offence category (art. 16) and limitation period (art. 60) checks. A unit whose
ops cannot be applied is left out: nothing is guessed.
"""

from coliziune.contracts import Finding
from coliziune.tools.changes import apply_ops, get_change_set, ops_on
from coliziune.tools.checks.category import category_change, limitation_change
from coliziune.tools.store import Store

ART_16 = "md/cp/art-16"
ART_60 = "md/cp/art-60"
TEXT_OPS = frozenset({"replace", "substitute", "delete_words", "append_words"})
"""Operations that change the text of a unit that exists; inserts and repeals have no before and after."""


def run_checks(store: Store, change_set_id: str) -> list[Finding]:
    """Findings of the rule-based checks on the latest revision of the change set, in the order of its ops."""
    change_set = get_change_set(store, change_set_id)
    day = change_set.base_date
    art16 = store.version_at(ART_16, day)
    art60 = store.version_at(ART_60, day)
    targets = dict.fromkeys(op.target for op in change_set.ops if op.op in TEXT_OPS)

    findings: list[Finding] = []
    for target in targets:
        before = store.version_at(target, day)
        if before is None or not before.text:
            continue
        try:
            after = apply_ops(before.text, ops_on(change_set, target))
        except ValueError:
            continue
        if after is None:
            continue
        if art16 is not None and (finding := category_change(before, after, art16)):
            findings.append(finding)
        if art60 is not None and (finding := limitation_change(before, after, art60)):
            findings.append(finding)
    return findings
