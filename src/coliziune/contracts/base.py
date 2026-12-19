"""Base class shared by every contract model."""

from pydantic import BaseModel, ConfigDict


class ContractModel(BaseModel):
    """Strict base: unknown keys are rejected, so a typo fails loudly."""

    model_config = ConfigDict(extra="forbid")
