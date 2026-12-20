import asyncio
from pathlib import Path

import pytest
from pydantic_ai.mcp import MCPToolset

from coliziune.bench.golden import load_golden
from coliziune.bench.report import load
from coliziune.bench.runner import RunPlan, read_results, run, shard
from coliziune.bench.snapshot import fingerprint_rows
from coliziune.contracts import ModelEntry
from coliziune.harness.fake_model import start_in_thread
from coliziune.tools.server import fake_server

SMOKE = Path("bench/golden/smoke.jsonl")
FIXTURE_CORPUS = Path("tests/fixtures/corpus/cp-sample.sql")


def test_fingerprint_sensitive_to_content_and_table_name():
    input_rows = [("versions", [("article", "text", None)]), ("chunks", [])]
    first, counts = fingerprint_rows(input_rows)
    assert first == fingerprint_rows(input_rows)[0]
    assert counts == {"versions": 1, "chunks": 0}
    assert first != fingerprint_rows([("versions", [("article", "updated", None)]), ("chunks", [])])[0]
    assert first != fingerprint_rows([("other", [("article", "text", None)]), ("chunks", [])])[0]


def test_shards_are_disjoint_and_cover_the_cases():
    cases = load_golden(SMOKE)
    parts = [shard(cases, index, 2) for index in range(2)]
    assert sorted(c.id for part in parts for c in part) == sorted(c.id for c in cases)
    assert not {c.id for c in parts[0]} & {c.id for c in parts[1]}
    with pytest.raises(ValueError):
        shard(cases, 2, 2)


def test_two_shards_are_reported_as_one_run(tmp_path):
    server, url = start_in_thread()
    entry = ModelEntry(
        id="fake-structured",
        endpoint=url,
        model="coliziune-fake",
        tool_calling="structured",
        context=32768,
        temperature=0.1,
    )
    try:
        for index in range(2):
            plan = RunPlan(
                run_dir=tmp_path / f"worker-{index}",
                golden=SMOKE,
                models=[entry],
                modes=["bare"],
                split="all",
                corpus=FIXTURE_CORPUS,
                shard_index=index,
                shard_count=2,
            )
            toolset = lambda: MCPToolset(fake_server(FIXTURE_CORPUS, benchmark=SMOKE))  # noqa: E731
            asyncio.run(run(plan, toolset, progress=lambda _: None))
    finally:
        server.shutdown()
    lines = [line for i in range(2) for line in read_results(tmp_path / f"worker-{i}")]
    assert sorted(line.case_id for line in lines) == sorted(c.id for c in load_golden(SMOKE))
    report = load([tmp_path / "worker-0", tmp_path / "worker-1"])
    assert len(report.cells[("fake-structured", "bare")].lines) == len(load_golden(SMOKE))
    with pytest.raises(ValueError, match="repeats"):
        load([tmp_path / "worker-0", tmp_path / "worker-0"])


@pytest.mark.integration
def test_snapshot_postgres_is_repeatable_and_read_only():
    from coliziune.bench.snapshot import fingerprint_corpus
    from coliziune.db import apply_migrations, connect

    with connect() as conn:
        apply_migrations(conn)
        conn.commit()
        first, counts = fingerprint_corpus(conn)
        second, repeated = fingerprint_corpus(conn)
    assert first == second
    assert counts == repeated
    assert set(counts) == {"acts", "provisions", "versions", "references", "chunks"}
