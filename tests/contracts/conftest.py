"""Shared fixtures for the contract tests. Example data lives in examples.py."""

import pytest


@pytest.fixture
def copy_of():
    """Deep copy of an example so a test can mutate it."""
    import copy

    return copy.deepcopy
