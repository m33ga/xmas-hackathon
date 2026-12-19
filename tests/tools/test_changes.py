import dataclasses

import pytest

from coliziune.contracts import AmendmentOp
from coliziune.tools.changes import apply_change_set, apply_ops, get_change_set
from coliziune.tools.errors import ChangeSetNotFound
from coliziune.tools.store import MemoryStore, load_change_sets
from tests.tools.examples import fixture_store

PENALTY_CUT = "manual-5b1c2f3a-8d4e-4c6b-9a7f-0e1d2c3b4a51"
BROKEN_REFERENCE_TARGET = "md/cp/art-326/alin-4"
SANCTION = (
    "se pedepsesc cu amendă de la 500 la 1.500 unități convenționale sau cu închisoare de pînă la 3 ani."
)


def op(kind: str, **fields: str) -> AmendmentOp:
    return AmendmentOp(target="md/cp/art-326/alin-1", op=kind, confidence="rule", **fields)  # type: ignore[arg-type]


def store_with_change_sets() -> MemoryStore:
    return dataclasses.replace(fixture_store(), change_sets=load_change_sets())


@pytest.mark.parametrize(
    ("ops", "after"),
    [
        pytest.param([op("replace", text="(1) Nou.")], "(1) Nou.", id="replace"),
        pytest.param([op("repeal")], "", id="repeal"),
        pytest.param(
            [op("substitute", find="pînă la 3 ani", text="pînă la 5 ani")],
            SANCTION.replace("3 ani", "5 ani"),
            id="substitute",
        ),
        pytest.param(
            [op("delete_words", find="cu amendă de la 500 la 1.500 unități convenționale sau ")],
            "se pedepsesc cu închisoare de pînă la 3 ani.",
            id="delete-words",
        ),
        pytest.param(
            [op("append_words", text=", iar persoana juridică se pedepsește cu amendă")],
            SANCTION[:-1] + ", iar persoana juridică se pedepsește cu amendă.",
            id="append-before-the-final-period",
        ),
        pytest.param(
            [
                op("substitute", find="3 ani", text="4 ani"),
                op("substitute", find="4 ani", text="6 ani"),
            ],
            SANCTION.replace("3 ani", "6 ani"),
            id="in-order",
        ),
    ],
)
def test_apply_ops(ops: list[AmendmentOp], after: str):
    assert apply_ops(SANCTION, ops) == after


def test_insert_creates_a_unit():
    insert = AmendmentOp(
        target="md/cp/art-326/alin-4",
        op="insert",
        text="(4) Nou.",
        position={"after": "md/cp/art-326/alin-3"},
        confidence="rule",
    )

    assert apply_ops(None, [insert]) == "(4) Nou."


@pytest.mark.parametrize(
    ("text", "ops", "message"),
    [
        pytest.param(SANCTION, [op("substitute", find="10 ani", text="5 ani")], "not in", id="missing-words"),
        pytest.param(None, [op("append_words", text="x")], "does not exist", id="missing-unit"),
    ],
)
def test_nothing_is_guessed(text: str | None, ops: list[AmendmentOp], message: str):
    with pytest.raises(ValueError, match=message):
        apply_ops(text, ops)


def test_get_change_set_latest_and_by_revision():
    store = store_with_change_sets()

    assert get_change_set(store, PENALTY_CUT).revision == 1
    assert get_change_set(store, PENALTY_CUT, revision=1).ops[0].target == "md/cp/art-326/alin-1"
    with pytest.raises(ChangeSetNotFound, match="revision 2"):
        get_change_set(store, PENALTY_CUT, revision=2)
    with pytest.raises(ChangeSetNotFound, match="no change set manual-x"):
        get_change_set(store, "manual-x")


def test_apply_change_set_shows_the_text_in_force_and_the_new_text():
    result = apply_change_set(store_with_change_sets(), PENALTY_CUT, "md/cp/art-326/alin-1")

    assert result.before is not None
    assert result.before.endswith("sau cu închisoare de pînă la 3 ani.")  # the 2009 text
    assert result.after is not None
    assert result.after.endswith("sau cu închisoare de până la 5 ani.")
    assert result.truncated is False


def test_apply_change_set_on_a_new_unit_and_trimmed():
    store = store_with_change_sets()
    broken = next(cs for cs in store.change_sets.values() if cs[-1].ops[0].target == BROKEN_REFERENCE_TARGET)

    result = apply_change_set(store, broken[-1].id, BROKEN_REFERENCE_TARGET, max_chars=20)

    assert result.before is None
    assert result.after is not None
    assert len(result.after) == 20
    assert result.truncated is True
