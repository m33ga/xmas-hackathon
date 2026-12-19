"""`from_edits(draft, current)`: proposal edits to operations, checked against the text at the base date."""

from datetime import date

import pytest

from coliziune.amendments import EditsRejected, InMemoryText, StaleEdits, TextVersion, from_edits
from coliziune.contracts import (
    EditProvision,
    InsertProvision,
    Position,
    ProposalDraft,
    ProposalEdit,
    RepealProvision,
)

BASE = date(2026, 12, 19)
ALIN_1 = "md/cp/art-326/alin-1"
ALIN_3 = "md/cp/art-326/alin-3"


@pytest.fixture
def corpus() -> InMemoryText:
    return InMemoryText(
        [
            (ALIN_1, date(2002, 4, 18), "(1) Textul inițial."),
            (ALIN_1, date(2024, 1, 25), "(1) Textul din 2024."),
            ("md/cp/art-326/alin-2", date(2002, 4, 18), "(2) Al doilea."),
            (ALIN_3, date(2002, 4, 18), "(3) Al treilea."),
        ]
    )


def _draft(*edits: ProposalEdit) -> ProposalDraft:
    return ProposalDraft(title="Test", base_date=BASE, edits=list(edits))


def test_in_memory_text() -> None:
    text = InMemoryText([(ALIN_1, date(2024, 1, 25), "nou"), (ALIN_1, date(2002, 4, 18), "vechi")])
    assert text.version_at(ALIN_1, date(2010, 1, 1)) == TextVersion(date(2002, 4, 18), "vechi")
    assert text.version_at(ALIN_1, date(2000, 1, 1)) is None
    assert text.latest(ALIN_1) == TextVersion(date(2024, 1, 25), "nou")
    assert text.latest("md/cp/art-1") is None


def test_edits_become_operations(corpus: InMemoryText) -> None:
    ops = from_edits(
        _draft(
            EditProvision(target=ALIN_1, text="(1) Text nou."),
            InsertProvision(
                target="md/cp/art-326/alin-1-1", position=Position(after=ALIN_1), text="(1¹) Nou."
            ),
            InsertProvision(
                target="md/cp/art-326/alin-1-2",
                position=Position(after="md/cp/art-326/alin-1-1"),
                text="(1²) Al doilea nou.",
            ),
            RepealProvision(target=ALIN_3),
        ),
        corpus,
    )
    assert [(op.op, op.target) for op in ops] == [
        ("replace", ALIN_1),
        ("insert", "md/cp/art-326/alin-1-1"),
        ("insert", "md/cp/art-326/alin-1-2"),
        ("repeal", ALIN_3),
    ]
    assert ops[0].text == "(1) Text nou."
    assert ops[1].position == Position(after=ALIN_1)
    assert ops[3].text is None
    assert all(op.confidence == "rule" and op.source is None for op in ops)


def test_insert_before_existing_unit(corpus: InMemoryText) -> None:
    edit = InsertProvision(target="md/cp/art-326/alin-2-1", position=Position(before=ALIN_3), text="(2¹) X.")
    [op] = from_edits(_draft(edit), corpus)
    assert op.position == Position(before=ALIN_3)


def test_stale_edit_carries_current_text(corpus: InMemoryText) -> None:
    corpus.add(ALIN_3, date(2027, 1, 1), "(3) Textul din 2027.")
    draft = _draft(EditProvision(target=ALIN_1, text="(1) X."), RepealProvision(target=ALIN_3))
    with pytest.raises(StaleEdits) as raised:
        from_edits(draft, corpus)
    [stale] = raised.value.stale
    assert stale.target == ALIN_3
    assert stale.kind == "stale"
    assert stale.current_version == f"{ALIN_3}@2027-01-01"
    assert stale.current_text == "(3) Textul din 2027."


def test_stale_insert_target_created_after_base_date(corpus: InMemoryText) -> None:
    corpus.add("md/cp/art-326/alin-4", date(2027, 1, 1), "(4) Adăugat între timp.")
    edit = InsertProvision(target="md/cp/art-326/alin-4", position=Position(after=ALIN_3), text="(4) X.")
    with pytest.raises(StaleEdits) as raised:
        from_edits(_draft(edit), corpus)
    assert raised.value.stale[0].current_text == "(4) Adăugat între timp."


def test_stale_reported_with_other_problems(corpus: InMemoryText) -> None:
    corpus.add(ALIN_1, date(2027, 1, 1), "(1) Nou.")
    draft = _draft(
        EditProvision(target=ALIN_1, text="(1) X."), RepealProvision(target="md/cp/art-326/alin-9")
    )
    with pytest.raises(StaleEdits) as raised:
        from_edits(draft, corpus)
    assert [r.kind for r in raised.value.rejections] == ["stale", "missing"]


@pytest.mark.parametrize(
    ("edit", "kind"),
    [
        (EditProvision(target="md/cp/art-326/alin-9", text="(9) X."), "missing"),
        (RepealProvision(target="md/cp/art-326/alin-9"), "missing"),
        (
            InsertProvision(target=ALIN_3, position=Position(after="md/cp/art-326/alin-2"), text="(3) X."),
            "exists",
        ),
        (
            InsertProvision(
                target="md/cp/art-326/alin-5", position=Position(after="md/cp/art-326/alin-4"), text="(5) X."
            ),
            "anchor_missing",
        ),
        (
            InsertProvision(
                target="md/cp/art-326/alin-8", position=Position(before="md/cp/art-326/alin-9"), text="(8) X."
            ),
            "anchor_missing",
        ),
    ],
)
def test_rejected_edits(corpus: InMemoryText, edit: ProposalEdit, kind: str) -> None:
    with pytest.raises(EditsRejected) as raised:
        from_edits(_draft(edit), corpus)
    assert not isinstance(raised.value, StaleEdits)
    [rejection] = raised.value.rejections
    assert (rejection.target, rejection.kind) == (edit.target, kind)
    assert rejection.current_text is None


def test_target_not_yet_in_force_at_base_date(corpus: InMemoryText) -> None:
    corpus.add("md/cp/art-326/alin-5", date(2027, 1, 1), "(5) Viitor.")
    with pytest.raises(StaleEdits):
        from_edits(_draft(RepealProvision(target="md/cp/art-326/alin-5")), corpus)


def test_same_unit_inserted_twice(corpus: InMemoryText) -> None:
    edit = InsertProvision(target="md/cp/art-326/alin-4", position=Position(after=ALIN_3), text="(4) X.")
    with pytest.raises(EditsRejected) as raised:
        from_edits(_draft(edit, edit), corpus)
    assert [r.kind for r in raised.value.rejections] == ["exists"]
