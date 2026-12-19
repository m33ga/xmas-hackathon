from typing import Any

import pytest
from pydantic import ValidationError

from coliziune.contracts import AmendmentOp, Position
from tests.contracts.examples import AMENDMENT_OP


def op(**changes: Any) -> dict[str, Any]:
    return {**AMENDMENT_OP, **changes}


@pytest.mark.parametrize(
    "data",
    [
        op(op="insert", target="md/cp/art-326/alin-1-1", position={"before": "md/cp/art-326/alin-2"}),
        op(op="repeal", text=None),
        op(op="substitute", find="7 ani", text="5 ani"),
        op(op="delete_words", find="sau primirea", text=None),
        op(op="append_words", text=", precum și primirea"),
        op(confidence="model"),
        op(source=None),
    ],
)
def test_valid_ops(data: dict[str, Any]) -> None:
    AmendmentOp.model_validate(data)


@pytest.mark.parametrize(
    "data",
    [
        op(op="insert"),
        op(op="replace", position={"after": "md/cp/art-326/alin-1"}),
        op(op="replace", text=None),
        op(op="substitute", find=None),
        op(op="replace", find="x"),
        op(op="rewrite"),
        op(confidence="guess"),
        op(target="md/cp/art-326/alineat-1"),
        op(source={"act": "lege-2024", "unit": "art. I", "quote": "..."}),
    ],
)
def test_invalid_ops(data: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        AmendmentOp.model_validate(data)


@pytest.mark.parametrize("data", [{}, {"after": "md/cp/art-1", "before": "md/cp/art-2"}, {"after": "art-1"}])
def test_position_needs_exactly_one_valid_anchor(data: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        Position.model_validate(data)
