"""Resumable local benchmark matrix. Atomic trial records are the source of truth."""

import asyncio
import hashlib
import json
import platform
import subprocess
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic_ai.mcp import MCPToolset

from coliziune.contracts import ChangeSet, GoldenCase, Mode, ModelRegistry, RunResultLine
from coliziune.harness import run_review
from coliziune.harness.errors import ReviewFailed, ToolServerUnavailable
from coliziune.harness.retrieval import tools_url

from .scoring import score

Split = Literal["smoke", "dev", "test"]


def case_split(case_id: str) -> str:
    return "dev" if int(hashlib.sha256(case_id.encode()).hexdigest(), 16) % 5 == 0 else "test"


def read_cases(path: Path, split: Split) -> list[GoldenCase]:
    cases = [
        GoldenCase.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if len({case.id for case in cases}) != len(cases):
        raise ValueError("duplicate golden case id")
    if split != "smoke" and (path.name == "smoke.jsonl" or any(c.id.startswith("smoke-") for c in cases)):
        raise ValueError("historical smoke data is development-only; select --split smoke")
    selected = [case for case in cases if split == "smoke" or case_split(case.id) == split]
    if not selected:
        raise ValueError(f"no cases in split {split}")
    return sorted(selected, key=lambda case: case.id)


def write_json(path: Path, payload: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _git_commit() -> str:
    return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()


async def verify_tools(cases: list[GoldenCase], url: str) -> None:
    """Fail before spending model time if the isolated tool server has different inputs."""
    try:
        async with MCPToolset(url) as toolset:
            for case in cases:
                change_set = case.change_set
                raw = await toolset.direct_call_tool("get_change_set", {"id": change_set.id})
                if ChangeSet.model_validate(raw) != change_set:
                    raise ValueError(f"MCP input mismatch for {case.id}; start tools with --benchmark")
    except (RuntimeError, OSError) as exc:
        raise ToolServerUnavailable(f"benchmark tool preflight failed: {exc}") from exc


def trial_records(directory: Path) -> list[dict[str, Any]]:
    return [
        json.loads(file.read_text(encoding="utf-8")) for file in sorted((directory / "trials").glob("*.json"))
    ]


def export_records(directory: Path) -> None:
    records = trial_records(directory)
    for name, success in (("results.jsonl", True), ("failures.jsonl", False)):
        path = directory / name
        tmp = path.with_suffix(".tmp")
        rows = [r["line"] if success else r for r in records if (r["status"] == "ok") == success]
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        tmp.replace(path)


def execute_matrix(
    directory: Path,
    golden: Path,
    registry: ModelRegistry,
    models: list[str],
    modes: list[Mode],
    split: Split,
    repeats: int,
    corpus_snapshot: str,
    *,
    progress: Callable[[str], None] = print,
    reviewer: Callable[..., Any] = run_review,
    check_tools: bool = True,
    shard_index: int = 0,
    shard_count: int = 1,
) -> dict[str, int]:
    all_cases = read_cases(golden, split)
    if not 0 <= shard_index < shard_count <= len(all_cases):
        raise ValueError("shard index must be 0-based and shard count cannot exceed case count")
    cases = all_cases[shard_index::shard_count]
    if not models or not modes or repeats < 1 or not corpus_snapshot.strip():
        raise ValueError("models, modes, repeats and corpus snapshot are required")
    if len(set(models)) != len(models) or len(set(modes)) != len(modes):
        raise ValueError("duplicate model or mode")
    entries = [registry.get(model) for model in models]
    url = tools_url()
    manifest = {
        "schema": 1,
        "golden_sha256": hashlib.sha256(golden.read_bytes()).hexdigest(),
        "git_commit": _git_commit(),
        "git_dirty": bool(subprocess.check_output(["git", "status", "--porcelain"], text=True).strip()),
        "host_platform": platform.platform(),
        "python_version": platform.python_version(),
        "registry": registry.model_dump(mode="json"),
        "models": models,
        "modes": modes,
        "split": split,
        "repeats": repeats,
        "case_ids": [case.id for case in cases],
        "all_case_ids": [case.id for case in all_cases],
        "shard_index": shard_index,
        "shard_count": shard_count,
        "corpus_snapshot": corpus_snapshot,
        "tools_url": url,
    }
    directory.mkdir(parents=True, exist_ok=True)
    manifest_path = directory / "manifest.json"
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_text(encoding="utf-8"))
        if {key: value for key, value in previous.items() if key != "started_at"} != manifest:
            raise ValueError("resume refused: manifest differs; start a new run")
    else:
        write_json(manifest_path, {**manifest, "started_at": datetime.now(UTC).isoformat()})
        (directory / "golden.jsonl").write_bytes(golden.read_bytes())
    (directory / "trials").mkdir(exist_ok=True)
    if check_tools and any(mode != "bare" for mode in modes):
        asyncio.run(verify_tools(cases, url))
    total = len(cases) * len(models) * len(modes) * repeats
    index = 0
    try:
        # Model outermost: avoid repeated weight loading. Case ordering stays identical across modes/models.
        for entry in entries:
            for mode in modes:
                for case in cases:
                    for repeat in range(1, repeats + 1):
                        index += 1
                        path = directory / "trials" / f"{index:08d}.json"
                        if path.exists():
                            continue
                        progress(f"{index}/{total} {entry.id} {mode} {case.id} repeat {repeat}")
                        recorded = {"case_id": case.id, "model": entry.id, "mode": mode, "repeat": repeat}
                        started = time.perf_counter()
                        try:
                            result = reviewer(case.change_set, entry, mode, hardware=registry.hardware)
                            line = RunResultLine(
                                case_id=case.id,
                                model=entry.id,
                                mode=mode,
                                result=result,
                                scores=score(case, result),
                            )
                            write_json(
                                path, {**recorded, "status": "ok", "line": line.model_dump(mode="json")}
                            )
                        except ReviewFailed as exc:
                            write_json(
                                path,
                                {
                                    **recorded,
                                    "status": "model_failure",
                                    "error": str(exc),
                                    "seconds": time.perf_counter() - started,
                                },
                            )
                        # Infrastructure failures propagate and incomplete trials are retried on resume.
    finally:
        export_records(directory)
    rows = trial_records(directory)
    return {
        "planned": total,
        "completed": len(rows),
        "model_failures": sum(r["status"] != "ok" for r in rows),
    }
