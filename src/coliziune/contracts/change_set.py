"""Change set (contract 4) and proposal edits (contract 4a)."""

import re
from datetime import date
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AfterValidator, Field, model_validator

from coliziune.contracts.amendment import AmendmentOp, Position, Unparsed
from coliziune.contracts.base import ContractModel
from coliziune.contracts.ids import ProvisionIdStr

CHANGE_SET_ID_RE = re.compile(
    r"bill-[1-9]\d*-\d{4}|manual-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
)
"""`bill-{registration number}-{year}` or `manual-{uuid}` (lowercase uuid)."""


def bill_change_set_id(registration_number: int, year: int) -> str:
    """`bill-{registration number}-{year}`."""
    return validate_change_set_id(f"bill-{registration_number}-{year}")


def manual_change_set_id(proposal: UUID) -> str:
    """`manual-{uuid}`."""
    return f"manual-{proposal}"


def validate_change_set_id(value: str) -> str:
    """Return `value` unchanged, or raise ValueError when it is not a change set id."""
    if CHANGE_SET_ID_RE.fullmatch(value) is None:
        raise ValueError(f"malformed change set id: {value!r}")
    return value


ChangeSetId = Annotated[str, AfterValidator(validate_change_set_id)]
ChangeSetStatus = Literal["reviewable", "not_reviewable"]


class BillOrigin(ContractModel):
    """The change set was built from a bill filed in Parliament."""

    kind: Literal["bill"] = "bill"
    bill_id: UUID


class ManualOrigin(ContractModel):
    """The change set is a manual proposal by a member."""

    kind: Literal["manual"] = "manual"
    author: UUID = Field(description="Member id")
    from_bill: UUID | None = Field(default=None, description="Bill the proposal started from, if any")


Origin = Annotated[BillOrigin | ManualOrigin, Field(discriminator="kind")]


class ChangeSet(ContractModel):
    """The operations of one bill or one manual proposal against a fixed base date."""

    schema_version: Literal[1] = 1
    id: ChangeSetId
    revision: int = Field(ge=1)
    status: ChangeSetStatus
    title: str
    origin: Origin
    base_date: date
    purpose: str | None = None
    ops: list[AmendmentOp] = Field(default_factory=list)
    unparsed: list[Unparsed] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        prefix = "bill-" if self.origin.kind == "bill" else "manual-"
        if not self.id.startswith(prefix):
            raise ValueError(f"a {self.origin.kind} change set id must start with {prefix!r}")
        if (self.status == "reviewable") != bool(self.ops):
            raise ValueError("status is 'reviewable' exactly when there is at least one op")
        return self


class EditProvision(ContractModel):
    """Replace the whole text of an existing unit; becomes a `replace` op."""

    action: Literal["edit"] = "edit"
    target: ProvisionIdStr
    text: str


class InsertProvision(ContractModel):
    """Add a new unit; becomes an `insert` op."""

    action: Literal["insert"] = "insert"
    target: ProvisionIdStr = Field(description="The id the new unit will have")
    position: Position
    text: str


class RepealProvision(ContractModel):
    """Repeal a unit; becomes a `repeal` op."""

    action: Literal["repeal"] = "repeal"
    target: ProvisionIdStr


ProposalEdit = Annotated[EditProvision | InsertProvision | RepealProvision, Field(discriminator="action")]


class ProposalDraft(ContractModel):
    """What the UI sends for a manual proposal (POST /proposals and /proposals/{id}/revisions)."""

    title: str
    purpose: str | None = None
    base_date: date
    from_bill: UUID | None = None
    edits: list[ProposalEdit] = Field(min_length=1)
