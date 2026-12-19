"""Check finding (contract 6): same shape for deterministic checks and the model."""

from typing import Literal

from pydantic import Field

from coliziune.contracts.base import ContractModel
from coliziune.contracts.ids import ProvisionIdStr, VersionIdStr

FindingKind = Literal[
    "broken_reference",
    "category_change",
    "limitation_change",
    "removed_safeguard",
    "undefined_term",
    "affected_provision",
    "conflict",
    "other",
]
Severity = Literal["high", "medium", "low"]
FindingSource = Literal["check", "model"]


class Finding(ContractModel):
    """One problem found in a change set."""

    kind: FindingKind
    severity: Severity
    title: str
    explanation: str
    target: ProvisionIdStr
    citations: list[VersionIdStr] = Field(default_factory=list, description="Version ids it rests on")
    source: FindingSource
