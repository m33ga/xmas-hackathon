"""Shared test data for the tools: the WS1 corpus fixture, loaded once."""

import zlib
from collections.abc import Sequence
from datetime import date
from functools import cache
from pathlib import Path

from coliziune.contracts import ProvisionId, ProvisionVersion
from coliziune.embeddings import DIMENSIONS, normalised
from coliziune.tools.similarity import trigrams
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
    """A store holding the given versions, with one provision row per provision id and parents made up.

    Ordinals follow the corpus fixture: an article's ordinal is its number, and a unit inside a
    provision is numbered by position among the versions given.
    """
    provisions: dict[str, Provision] = {}
    by_id: dict[str, list[ProvisionVersion]] = {}
    for version in versions:
        pid = version.provision_id
        by_id.setdefault(pid, []).append(version)
        if pid in provisions:
            continue
        parsed = ProvisionId.parse(pid)
        parent = str(parsed.parent) if parsed.parent else None
        if parent is None:
            ordinal = int(parsed.leaf.value.split("-")[0])
        else:
            ordinal = len([p for p in provisions.values() if p.parent_id == parent]) + 1
        provisions[pid] = Provision(pid, "cp", parent, ordinal)
    return MemoryStore(acts={}, provisions=provisions, versions=by_id, references=[])


class TrigramEmbedder:
    """A deterministic stand-in for bge-m3: letter trigrams hashed into 1024 dimensions, normalised.

    Texts that share trigrams get close vectors, so semantic search can be tested without a model.
    """

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    @staticmethod
    def _vector(text: str) -> list[float]:
        vector = [0.0] * DIMENSIONS
        for gram, count in trigrams(text).items():
            vector[zlib.crc32(gram.encode("utf-8")) % DIMENSIONS] += count
        return normalised(vector)
