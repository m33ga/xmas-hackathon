import dataclasses

import pytest

from coliziune.contracts import AmendmentOp, ChangeSet
from coliziune.tools.checks.run import run_checks
from coliziune.tools.errors import ChangeSetNotFound
from coliziune.tools.store import MemoryStore, load_change_sets
from tests.tools.examples import fixture_store

TARGET = "md/cp/art-326/alin-1"
"""Its 2009 text ends "sau cu închisoare de pînă la 3 ani.": a less serious offence, limitation 5 years."""


def store_with(*ops: AmendmentOp) -> tuple[MemoryStore, str]:
    """The fixture corpus and one change set with these ops, based on the penalty cut fixture."""
    fixtures = load_change_sets()
    base = next(revisions[-1] for revisions in fixtures.values() if revisions[-1].ops[0].target == TARGET)
    change_set = base.model_copy(update={"ops": list(ops)})
    ChangeSet.model_validate(change_set.model_dump())
    return dataclasses.replace(fixture_store(), change_sets={change_set.id: [change_set]}), change_set.id


def substitute(find: str, text: str, target: str = TARGET) -> AmendmentOp:
    return AmendmentOp(target=target, op="substitute", find=find, text=text, confidence="rule")


def test_harsher_penalty_gives_category_and_limitation_findings():
    store, change_set_id = store_with(substitute("pînă la 3 ani", "pînă la 7 ani"))

    findings = run_checks(store, change_set_id)

    assert [(f.kind, f.severity, f.target) for f in findings] == [
        ("category_change", "medium", TARGET),
        ("limitation_change", "medium", TARGET),
    ]
    assert findings[0].citations == [
        f"{TARGET}@2009-04-14",
        "md/cp/art-16/alin-3@2009-04-14",
        "md/cp/art-16/alin-4@2009-04-14",
    ]
    assert findings[1].citations == [
        f"{TARGET}@2009-04-14",
        "md/cp/art-60/alin-1/lit-b@2009-04-14",
        "md/cp/art-60/alin-1/lit-c@2009-04-14",
    ]
    assert "din categoria „mai puțin gravă” în categoria „gravă”" in findings[0].explanation


def test_milder_penalty_is_high():
    store, change_set_id = store_with(substitute("pînă la 3 ani", "pînă la 2 ani"))

    assert [f.severity for f in run_checks(store, change_set_id)] == ["high", "high"]


def test_same_category_gives_nothing():
    store, change_set_id = store_with(substitute("pînă la 3 ani", "pînă la 4 ani"))

    assert run_checks(store, change_set_id) == []


def test_the_penalty_cut_fixture_keeps_the_2009_category():
    # The fixture moves art. 326 alin. (1) to 5 years; in the 2009 text it was 3, so the category stays
    store = dataclasses.replace(fixture_store(), change_sets=load_change_sets())
    change_set_id = next(cs[-1].id for cs in store.change_sets.values() if cs[-1].ops[0].target == TARGET)

    kinds = [finding.kind for finding in run_checks(store, change_set_id)]

    assert "category_change" not in kinds
    assert "limitation_change" not in kinds


@pytest.mark.parametrize(
    "op",
    [
        pytest.param(substitute("10 ani", "5 ani"), id="words-not-in-the-text"),
        pytest.param(
            AmendmentOp(
                target="md/cp/art-326/alin-4",
                op="insert",
                text="(4) ...",
                position={"after": "md/cp/art-326/alin-3"},
                confidence="rule",
            ),
            id="insert",
        ),
        pytest.param(AmendmentOp(target=TARGET, op="repeal", confidence="rule"), id="repeal"),
        pytest.param(substitute("Primirea", "Pretinderea", target="md/cp/art-999"), id="unknown-unit"),
    ],
)
def test_ops_the_checks_cannot_judge_are_left_out(op: AmendmentOp):
    store, change_set_id = store_with(op)

    assert run_checks(store, change_set_id) == []


def test_unknown_change_set():
    with pytest.raises(ChangeSetNotFound):
        run_checks(fixture_store(), "manual-nothing")
