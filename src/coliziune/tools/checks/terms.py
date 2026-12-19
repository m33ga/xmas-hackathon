"""Undefined terms check (contract 6): a change that removes the definition of a term the law still uses.

For a unit the change set repeals or rewrites, the terms its text in force defines ("Prin X se înțelege",
"X se consideră") are looked up after the change. A term is still defined when the new text, a unit the
change set inserts or replaces, or another provision in force defines it. Otherwise every provision in force
outside the changed units that uses the term (its words in a row, in any form) is affected, and the
finding cites the old definition and up to `MAX_CITED_USES` of them.
"""

from datetime import date

from coliziune.contracts import ChangeSet, Finding, ProvisionVersion
from coliziune.tools.definitions import defined_terms, defines, term_stems, uses_term
from coliziune.tools.store import Store, document_order, enclosing_ids
from coliziune.tools.text import cited_as

MAX_CITED_USES = 3


def undefined_terms(
    store: Store, change_set: ChangeSet, before: ProvisionVersion, after: str
) -> list[Finding]:
    """A finding for each term `before` defines that is no longer defined after the change but still used."""
    target = before.provision_id
    day = change_set.base_date
    act = target.split("/")[1]
    changed = {op.target for op in change_set.ops}
    findings: list[Finding] = []
    for term in defined_terms(before.text):
        words = set(term_stems(term))
        if _still_defined(store, change_set, target, words, after):
            continue
        users = _users(store, term, day, act, changed | set(enclosing_ids(target)))
        if users:
            findings.append(_finding(before, term, after, users))
    return findings


def _still_defined(store: Store, change_set: ChangeSet, target: str, words: set[str], after: str) -> bool:
    """True when the term itself, not a longer one ("persoană cu înaltă funcție de răspundere"), is still
    defined after the change: in the new text, in a unit the change set writes, or elsewhere in force."""
    new_texts = [after] + [
        op.text or "" for op in change_set.ops if op.op in ("insert", "replace") and op.target != target
    ]
    if any(_defines_exactly(words, text) for text in new_texts):
        return True
    around = set(enclosing_ids(target))
    changed = {op.target for op in change_set.ops}
    return any(
        _defines_exactly(words, version.text)
        for version in store.definition_candidates(change_set.base_date, target.split("/")[1])
        if version.provision_id not in around | changed
        and not _inside(version.provision_id, changed | {target})
    )


def _defines_exactly(words: set[str], text: str) -> bool:
    match = defines(words, text)
    return match is not None and match[1] == 0


def _users(store: Store, term: str, day: date, act: str, excluded: set[str]) -> list[ProvisionVersion]:
    """Provisions in force that use the term, the most precise unit of each, in the order of the law."""
    stems = term_stems(term)
    found = [
        version
        for version in store.versions_mentioning(stems, day, act)
        if version.provision_id not in excluded
        and not _inside(version.provision_id, excluded)
        and uses_term(version.text, stems)
    ]
    ids = {version.provision_id for version in found}
    precise = [v for v in found if not any(other.startswith(v.provision_id + "/") for other in ids)]
    return sorted(precise, key=lambda version: document_order(store, version.provision_id))


def _inside(provision_id: str, units: set[str]) -> bool:
    return any(provision_id.startswith(unit + "/") for unit in units)


def _finding(before: ProvisionVersion, term: str, after: str, users: list[ProvisionVersion]) -> Finding:
    action = "abrogă" if not after.strip() else "schimbă"
    examples = ", ".join(cited_as(user.provision_id) for user in users[:MAX_CITED_USES])
    count = len(users)
    used = provisions_count(count)
    return Finding(
        kind="undefined_term",
        severity="medium",
        title="Termen folosit care rămâne fără definiție",
        explanation=(
            f"Modificarea {action} definiția termenului „{term}” din {cited_as(before.provision_id)}, iar "
            f"nicio altă prevedere în vigoare nu îl definește. Termenul este folosit în continuare în {used} "
            f"în vigoare, de exemplu {examples}."
        ),
        target=before.provision_id,
        citations=[before.version_id] + [user.version_id for user in users[:MAX_CITED_USES]],
        source="check",
    )


def provisions_count(count: int) -> str:
    """ "o prevedere", "18 prevederi", "29 de prevederi": Romanian adds "de" after 20 to 99 and after 00."""
    if count == 1:
        return "o prevedere"
    rest = count % 100
    return f"{count} de prevederi" if rest == 0 or rest >= 20 else f"{count} prevederi"
