"""Shared test data for the tools: the WS1 corpus fixture, loaded once."""

from datetime import date
from functools import cache
from pathlib import Path

from coliziune.contracts import ProvisionVersion
from coliziune.tools.store import FIXTURE_CORPUS, MemoryStore, Provision, load_sql_fixture

ROOT = Path(__file__).parents[2]
BASE = date(2009, 4, 14)
"""`valid_from` of every version in the corpus fixture."""
TODAY = date(2026, 12, 19)


@cache
def fixture_store() -> MemoryStore:
    """The corpus fixture in memory. Shared between tests: do not change it."""
    return load_sql_fixture(ROOT / FIXTURE_CORPUS)


def small_store(*versions: ProvisionVersion) -> MemoryStore:
    """A store holding the given versions, with one provision row per provision id and parents made up."""
    provisions = {}
    by_id: dict[str, list[ProvisionVersion]] = {}
    for version in versions:
        pid = version.provision_id
        parent, _, _ = pid.rpartition("/")
        has_parent = parent.count("/") >= 2
        ordinal = len([p for p in provisions.values() if p.parent_id == parent]) + 1
        provisions.setdefault(pid, Provision(pid, "cp", parent if has_parent else None, ordinal))
        by_id.setdefault(pid, []).append(version)
    return MemoryStore(acts={}, provisions=provisions, versions=by_id, references=[])
