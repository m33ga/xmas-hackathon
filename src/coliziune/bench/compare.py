"""Compare independent local workers without silently joining incompatible trials."""

import hashlib
import json
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

from .report import case_interval
from .runner import read_cases, trial_records

_MATCH_FIELDS = ("golden_sha256", "git_commit", "split", "corpus_snapshot", "repeats")


def compare(directories: list[Path]) -> str:
    if not directories:
        raise ValueError("at least one run is required")
    manifests = [json.loads((path / "manifest.json").read_text(encoding="utf-8")) for path in directories]
    baseline = manifests[0]
    if any(manifest.get("git_dirty", True) for manifest in manifests):
        raise ValueError("comparison requires clean checkouts")
    for manifest in manifests[1:]:
        if any(manifest[field] != baseline[field] for field in _MATCH_FIELDS):
            raise ValueError("worker manifests differ in corpus, golden set, commit, split or repeats")
    full_ids = [case.id for case in read_cases(directories[0] / "golden.jsonl", baseline["split"])]
    expected = len(full_ids) * baseline["repeats"]
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    worker_groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    worker_names: set[str] = set()
    settings: dict[str, dict] = {}
    actual: set[tuple[str, str, str, int]] = set()
    for path, manifest in zip(directories, manifests, strict=True):
        if hashlib.sha256((path / "golden.jsonl").read_bytes()).hexdigest() != manifest["golden_sha256"]:
            raise ValueError("worker golden copy does not match its manifest")
        if path.name in worker_names:
            raise ValueError("duplicate run directory name; give each worker a unique run id")
        worker_names.add(path.name)
        if manifest.get("all_case_ids", full_ids) != full_ids:
            raise ValueError("worker case set differs")
        shard_index, shard_count = manifest.get("shard_index", 0), manifest.get("shard_count", 1)
        if (
            not 0 <= shard_index < shard_count <= len(full_ids)
            or manifest["case_ids"] != full_ids[shard_index::shard_count]
        ):
            raise ValueError("invalid worker case shard")
        for entry in manifest["registry"]["models"]:
            if entry["id"] not in manifest["models"]:
                continue
            config = {k: v for k, v in entry.items() if k != "endpoint"}
            if entry["id"] in settings and settings[entry["id"]] != config:
                raise ValueError(f"model settings differ for {entry['id']}")
            settings[entry["id"]] = config
        for model in manifest["models"]:
            for mode in manifest["modes"]:
                grouped[model, mode]  # include groups that have not completed any trial
        for row in trial_records(path):
            model, mode, case, repeat = (row[key] for key in ("model", "mode", "case_id", "repeat"))
            key = model, mode, case, repeat
            if (
                model not in manifest["models"]
                or mode not in manifest["modes"]
                or case not in manifest["case_ids"]
                or not 1 <= repeat <= manifest["repeats"]
            ):
                raise ValueError(f"unexpected trial {key}")
            if key in actual:
                raise ValueError(f"duplicate trial across runs: {key}")
            actual.add(key)
            grouped[model, mode].append(row)
            worker_groups[path.name, model, mode].append(row)
    lines = [
        "# Local model comparison",
        "",
        f"- Corpus snapshot: {baseline['corpus_snapshot']}",
        f"- Golden SHA-256: {baseline['golden_sha256']}",
        f"- Commit: {baseline['git_commit']}",
        f"- Split: {baseline['split']}; cases: {len(full_ids)}; repetitions: {baseline['repeats']}",
        "",
        "| Model | Mode | Trials / expected | Failures | F1 [95% CI] |",
        "|---|---|---:|---:|---:|",
    ]
    for (model, mode), rows in sorted(grouped.items()):
        failures = sum(row["status"] != "ok" for row in rows)
        mean, low, high = case_interval(rows)
        metric = f"{mean:.3f} [{low:.3f}, {high:.3f}]" if len(rows) == expected else "incomplete"
        lines.append(f"| {model} | {mode} | {len(rows)}/{expected} | {failures} | {metric} |")
    lines += [
        "",
        "## Worker latency (not pooled across hardware)",
        "",
        "| Worker | Hardware | Model | Mode | Trials | Median seconds |",
        "|---|---|---|---|---:|---:|",
    ]
    hardware = {p.name: m["registry"]["hardware"] for p, m in zip(directories, manifests, strict=True)}
    for (worker, model, mode), rows in sorted(worker_groups.items()):
        times = [
            r["line"]["result"]["usage"]["seconds"] if r["status"] == "ok" else r["seconds"] for r in rows
        ]
        lines.append(
            f"| {worker} | {hardware[worker]} | {model} | {mode} | "
            f"{len(rows)} | {statistics.median(times):.2f} |"
        )
    if len({(s["context"], s["temperature"]) for s in settings.values()}) > 1:
        lines += [
            "",
            "Warning: model context or temperature differs; this is not a controlled model comparison.",
        ]
    lines += [
        "",
        "Model output failures count as F1 zero. Missing trials are not treated as zero or success. "
        "Snapshot identity is only verified when workers used actual matching fingerprints. "
        "Smoke and scripted runs are not real model-quality evidence.",
        "",
    ]
    return "\n".join(lines)
