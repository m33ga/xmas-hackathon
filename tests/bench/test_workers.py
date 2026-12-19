import json
from pathlib import Path

import pytest

from coliziune.bench.compare import compare
from coliziune.bench.runner import execute_matrix, trial_records
from coliziune.bench.snapshot import fingerprint_rows
from coliziune.contracts import ReviewResult, load_registry

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "bench/golden/smoke.jsonl"


def test_fingerprint_sensitive_to_content_and_table_name():
    input_rows = [("versions", [("article", "text", None)]), ("chunks", [])]
    first, counts = fingerprint_rows(input_rows)
    assert first == fingerprint_rows(input_rows)[0]
    assert counts == {"versions": 1, "chunks": 0}
    assert first != fingerprint_rows([("versions", [("article", "updated", None)]), ("chunks", [])])[0]
    assert first != fingerprint_rows([("other", [("article", "text", None)]), ("chunks", [])])[0]


def test_shards_and_comparison(tmp_path):
    registry = load_registry(ROOT / "config/models.yaml")
    fixture = ReviewResult.model_validate_json(
        (ROOT / "tests/fixtures/reviews/bare.json").read_text(encoding="utf-8")
    )

    def result(change_set, entry, mode, **kwargs):
        return fixture.model_copy(update={"change_set_id": change_set.id, "model": entry.id, "mode": mode})

    workers = [tmp_path / "mac", tmp_path / "pc"]
    for index, directory in enumerate(workers):
        execute_matrix(
            directory,
            GOLDEN,
            registry,
            ["fake-structured"],
            ["bare"],
            "smoke",
            2,
            "sha256:fixture",
            reviewer=result,
            check_tools=False,
            shard_index=index,
            shard_count=2,
        )
        manifest_path = directory / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        # Test inputs simulate matching clean worker snapshots.
        manifest["git_dirty"] = False
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert len(trial_records(workers[0])) == 6
    assert len(trial_records(workers[1])) == 4
    combined = compare(workers)
    assert "10/10" in combined
    assert "Worker latency (not pooled across hardware)" in combined
    assert "incomplete" in compare(workers[:1])
    path = workers[1] / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["corpus_snapshot"] = "different"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="manifests differ"):
        compare(workers)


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
