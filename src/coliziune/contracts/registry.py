"""Model registry (contract 8): `config/models.yaml`."""

from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import Field, model_validator

from coliziune.contracts.base import ContractModel

ToolCalling = Literal["native", "structured"]


class ModelEntry(ContractModel):
    """One model served by an OpenAI-compatible endpoint."""

    id: str = Field(min_length=1, description="Our name, used everywhere")
    endpoint: str = Field(pattern=r"^https?://", description="OpenAI-compatible base URL")
    model: str = Field(min_length=1, description="Name the server expects")
    tool_calling: ToolCalling
    context: int = Field(gt=0)
    temperature: float = Field(ge=0)
    timeout: float | None = Field(
        default=None,
        gt=0,
        description="Seconds to wait for one answer; unset: the client's default (600). "
        "A machine without a GPU needs more for long harness prompts",
    )
    notes: str | None = None


class ModelRegistry(ContractModel):
    """All models available to the harness and the benchmark."""

    models: list[ModelEntry]
    default: str | None = Field(
        default=None, description="Model id used when none is given; the first if unset"
    )
    hardware: str

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        ids = [entry.id for entry in self.models]
        if len(set(ids)) != len(ids):
            raise ValueError(f"duplicate model ids in {ids}")
        if self.default is not None and self.default not in ids:
            raise ValueError(f"default model {self.default!r} is not one of {ids}")
        return self

    @property
    def default_entry(self) -> ModelEntry:
        """The model for reviews that name none: the demo model."""
        return self.get(self.default) if self.default else self.models[0]

    def get(self, model_id: str) -> ModelEntry:
        """The entry with this id; KeyError when absent."""
        for entry in self.models:
            if entry.id == model_id:
                return entry
        raise KeyError(model_id)


def load_registry(path: Path | str) -> ModelRegistry:
    """Read and validate a model registry YAML file."""
    with Path(path).open(encoding="utf-8") as handle:
        return ModelRegistry.model_validate(yaml.safe_load(handle))
