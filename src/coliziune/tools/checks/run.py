"""`run_checks` (contract 5): the deterministic checks of contract 6 on one stored change set.

For every unit the change set modifies, inserts or repeals:

- a unit that existed must not lose the definition of a term the law still uses;
- new text must not cite provisions that will not exist;
- for a unit that existed and keeps text, safeguard wording must not disappear, and the offence category
  (art. 16) and limitation period (art. 60) of its sanction are compared before and after;
- a repealed unit must not take with it an exclusion or a condition that limits a benefit.

A unit whose ops cannot be applied is left out: nothing is guessed.
"""

from datetime import date

from coliziune.contracts import Finding
from coliziune.tools.changes import apply_ops, get_change_set, ops_on
from coliziune.tools.checks.category import (
    CATEGORY_ORDER,
    CATEGORY_UNITS,
    LIMITATION_UNITS,
    Basis,
    Category,
    category_change,
    limitation_change,
)
from coliziune.tools.checks.references import broken_references
from coliziune.tools.checks.safeguards import removed_safeguards, repealed_safeguards
from coliziune.tools.checks.terms import undefined_terms
from coliziune.tools.store import Store

ART_16 = "md/cp/art-16"
ART_60 = "md/cp/art-60"
TEXT_OPS = frozenset({"replace", "substitute", "delete_words", "append_words"})
"""Operations that change the text of a unit that exists."""


def run_checks(store: Store, change_set_id: str) -> list[Finding]:
    """Findings of the rule-based checks on the latest revision of the change set, in the order of its ops."""
    change_set = get_change_set(store, change_set_id)
    day = change_set.base_date
    art16 = _basis(store, ART_16, CATEGORY_UNITS, day)
    art60 = _basis(store, ART_60, LIMITATION_UNITS, day)
    targets = dict.fromkeys(op.target for op in change_set.ops if op.op in TEXT_OPS | {"insert", "repeal"})

    findings: list[Finding] = []
    for target in targets:
        version = store.version_at(target, day)
        before = version if version is not None and version.text else None
        try:
            after = apply_ops(before.text if before else None, ops_on(change_set, target))
        except ValueError:
            continue
        if before is not None:
            findings += undefined_terms(store, change_set, before, after or "")
        if not after:
            if before is not None:
                findings += repealed_safeguards(before)
            continue
        findings += broken_references(store, change_set, target, after)
        if before is None:
            continue
        findings += removed_safeguards(before, after)
        if art16 is not None and (finding := category_change(before, after, art16)):
            findings.append(finding)
        if art60 is not None and (finding := limitation_change(before, after, art60)):
            findings.append(finding)
    return findings


def _basis(store: Store, article: str, units: dict[Category, str], day: date) -> Basis | None:
    """The version in force of the unit behind each category; the article where the unit is missing.
    None when the article itself is not in force: the check is then skipped."""
    whole = store.version_at(article, day)
    if whole is None:
        return None
    basis = {}
    for category in CATEGORY_ORDER:
        unit = store.version_at(f"{article}/{units[category]}", day)
        basis[category] = unit if unit is not None and unit.text else whole
    return basis
