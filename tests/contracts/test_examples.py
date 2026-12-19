"""Every JSON example in docs/contracts.md validates and survives a JSON round trip."""

import json
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from coliziune.contracts import (
    AmendmentOp,
    ChangeSet,
    Finding,
    GoldenCase,
    ParseResult,
    ProposalDraft,
    ReviewRequest,
    ReviewResult,
    RunResultLine,
)
from tests.contracts.examples import (
    AMENDMENT_OP,
    CHANGE_SET,
    FINDING,
    GOLDEN_CASE,
    PROPOSAL_DRAFT,
    REVIEW_REQUEST,
    REVIEW_RESULT,
    RUN_RESULT_LINE,
    UNPARSED,
)

EXAMPLES: list[tuple[type[BaseModel], dict[str, Any]]] = [
    (AmendmentOp, AMENDMENT_OP),
    (ParseResult, {"ops": [AMENDMENT_OP], "unparsed": [UNPARSED]}),
    (ChangeSet, CHANGE_SET),
    (ProposalDraft, PROPOSAL_DRAFT),
    (Finding, FINDING),
    (ReviewRequest, REVIEW_REQUEST),
    (ReviewResult, REVIEW_RESULT),
    (GoldenCase, GOLDEN_CASE),
    (RunResultLine, RUN_RESULT_LINE),
]


@pytest.mark.parametrize(("model", "example"), EXAMPLES, ids=lambda x: getattr(x, "__name__", ""))
def test_example_validates_and_round_trips(model: type[BaseModel], example: dict[str, Any]) -> None:
    parsed = model.model_validate_json(json.dumps(example, ensure_ascii=False))
    assert model.model_validate_json(parsed.model_dump_json()) == parsed


@pytest.mark.parametrize(("model", "example"), EXAMPLES, ids=lambda x: getattr(x, "__name__", ""))
def test_unknown_key_rejected(model: type[BaseModel], example: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="extra"):
        model.model_validate({**example, "unexpected_key": 1})


@pytest.mark.parametrize("model", [AmendmentOp, ChangeSet, ReviewResult])
def test_schema_version_is_one(model: type[BaseModel]) -> None:
    example = {AmendmentOp: AMENDMENT_OP, ChangeSet: CHANGE_SET, ReviewResult: REVIEW_RESULT}[model]
    with pytest.raises(ValidationError):
        model.model_validate({**example, "schema_version": 2})
    without = {k: v for k, v in example.items() if k != "schema_version"}
    assert model.model_validate(without).schema_version == 1


def test_review_request_defaults() -> None:
    request = ReviewRequest.model_validate({"change_set_id": "bill-484-2026", "model": "m", "mode": "bare"})
    assert request.revision is None
    assert request.tool_budget == 8
