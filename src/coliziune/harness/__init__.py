"""Runs a review of a change set with any registered model (docs/architecture.md, review procedure)."""

import os

# Everything runs locally: no startup banner, no daily version check against the internet.
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1")

from coliziune.harness.registry import build_model, default_registry_path, load_models
from coliziune.harness.review import run_review

__all__ = ["build_model", "default_registry_path", "load_models", "run_review"]
