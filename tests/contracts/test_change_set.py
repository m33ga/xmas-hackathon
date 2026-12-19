from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from coliziune.contracts import (
    BillOrigin,
    ChangeSet,
    EditProvision,
    InsertProvision,
    ManualOrigin,
    ProposalDraft,
    RepealProvision,
    bill_change_set_id,
    manual_change_set_id,
)
from tests.contracts.examples import CHANGE_SET, PROPOSAL_DRAFT

AUTHOR = "5d0e6f1a-2b3c-4d5e-8f90-a1b2c3d4e5f6"


def test_bill_origin_is_discriminated() -> None:
    change_set = ChangeSet.model_validate(CHANGE_SET)
    assert isinstance(change_set.origin, BillOrigin)
    assert change_set.origin.bill_id == UUID("13273374-7799-4689-8965-4279d9dedb68")


def test_manual_origin_is_discriminated() -> None:
    manual_id = manual_change_set_id(UUID("9a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"))
    data = {**CHANGE_SET, "id": manual_id, "origin": {"kind": "manual", "author": AUTHOR, "from_bill": None}}
    change_set = ChangeSet.model_validate(data)
    assert isinstance(change_set.origin, ManualOrigin)
    assert change_set.origin.author == UUID(AUTHOR)
    assert change_set.origin.from_bill is None


@pytest.mark.parametrize(
    "origin",
    [
        {"kind": "manual", "bill_id": "13273374-7799-4689-8965-4279d9dedb68"},
        {"kind": "bill", "author": AUTHOR},
        {"kind": "email", "author": AUTHOR},
        {"bill_id": "13273374-7799-4689-8965-4279d9dedb68"},
    ],
)
def test_bad_origin_rejected(origin: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ChangeSet.model_validate({**CHANGE_SET, "origin": origin})


def test_id_prefix_must_match_origin() -> None:
    data = {**CHANGE_SET, "origin": {"kind": "manual", "author": AUTHOR}}
    with pytest.raises(ValidationError, match="must start with 'manual-'"):
        ChangeSet.model_validate(data)


@pytest.mark.parametrize(
    "change_set_id", ["bill-484", "bill-484-26", "manual-xyz", "Bill-484-2026", "484-2026"]
)
def test_bad_change_set_id(change_set_id: str) -> None:
    with pytest.raises(ValidationError):
        ChangeSet.model_validate({**CHANGE_SET, "id": change_set_id})


def test_change_set_id_helpers() -> None:
    assert bill_change_set_id(484, 2026) == "bill-484-2026"
    assert manual_change_set_id(UUID(AUTHOR)) == f"manual-{AUTHOR}"


def test_not_reviewable_has_no_ops() -> None:
    data = {**CHANGE_SET, "status": "not_reviewable", "ops": []}
    assert ChangeSet.model_validate(data).status == "not_reviewable"
    with pytest.raises(ValidationError):
        ChangeSet.model_validate({**CHANGE_SET, "status": "not_reviewable"})
    with pytest.raises(ValidationError):
        ChangeSet.model_validate({**CHANGE_SET, "ops": []})


@pytest.mark.parametrize("revision", [0, -1])
def test_revision_starts_at_one(revision: int) -> None:
    with pytest.raises(ValidationError):
        ChangeSet.model_validate({**CHANGE_SET, "revision": revision})


def test_proposal_edits_are_discriminated() -> None:
    draft = ProposalDraft.model_validate(PROPOSAL_DRAFT)
    assert [type(edit) for edit in draft.edits] == [EditProvision, InsertProvision, RepealProvision]


@pytest.mark.parametrize(
    "edit",
    [
        {"action": "edit", "target": "md/cp/art-326/alin-1"},
        {"action": "insert", "target": "md/cp/art-326/alin-1-1", "text": "(1¹) ..."},
        {"action": "repeal", "target": "md/cp/art-326/alin-3", "text": "x"},
        {"action": "replace", "target": "md/cp/art-326/alin-1", "text": "x"},
        {"target": "md/cp/art-326/alin-1", "text": "x"},
    ],
)
def test_bad_edit_rejected(edit: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ProposalDraft.model_validate({**PROPOSAL_DRAFT, "edits": [edit]})


def test_proposal_needs_edits() -> None:
    with pytest.raises(ValidationError):
        ProposalDraft.model_validate({**PROPOSAL_DRAFT, "edits": []})
