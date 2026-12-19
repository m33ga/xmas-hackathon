"""Amendment operation (contract 3): one parsed instruction from an amending law or a bill."""

from typing import Literal, Self

from pydantic import Field, model_validator

from coliziune.contracts.acts import ActId
from coliziune.contracts.base import ContractModel
from coliziune.contracts.ids import ProvisionIdStr

OpKind = Literal["replace", "insert", "repeal", "substitute", "delete_words", "append_words"]
Confidence = Literal["rule", "model", "unparsed"]

_NEEDS_TEXT: frozenset[str] = frozenset({"replace", "insert", "substitute", "append_words"})
_NEEDS_FIND: frozenset[str] = frozenset({"substitute", "delete_words"})


class Position(ContractModel):
    """Where an inserted unit goes: exactly one of `after` or `before`."""

    after: ProvisionIdStr | None = None
    before: ProvisionIdStr | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if (self.after is None) == (self.before is None):
            raise ValueError("position needs exactly one of 'after' or 'before'")
        return self


class AmendmentSource(ContractModel):
    """Where an operation comes from in the amending act."""

    act: ActId
    unit: str = Field(description="Unit of the amending act, e.g. 'art. I pct. 5'")
    quote: str = Field(description="The instruction as written")


class AmendmentOp(ContractModel):
    """One amendment operation against a provision."""

    schema_version: Literal[1] = 1
    target: ProvisionIdStr = Field(description="For insert, the id the new unit will have")
    op: OpKind
    text: str | None = None
    position: Position | None = None
    find: str | None = Field(default=None, description="Words to find, for substitute and delete_words")
    source: AmendmentSource | None = Field(
        default=None, description="Required for ops parsed from an act; None for manual proposal edits"
    )
    confidence: Confidence

    @model_validator(mode="after")
    def _fields_match_op(self) -> Self:
        if self.op in _NEEDS_TEXT and self.text is None:
            raise ValueError(f"op {self.op!r} needs 'text'")
        if (self.op == "insert") != (self.position is not None):
            raise ValueError("'position' is required for insert and only allowed there")
        if (self.op in _NEEDS_FIND) != (self.find is not None):
            raise ValueError("'find' is required for substitute and delete_words and only allowed there")
        return self


class Unparsed(ContractModel):
    """An instruction the parser could not read. Nothing is guessed."""

    quote: str
    reason: str


class ParseResult(ContractModel):
    """Output of `coliziune.amendments.parse(text, context)`."""

    ops: list[AmendmentOp] = Field(default_factory=list)
    unparsed: list[Unparsed] = Field(default_factory=list)
