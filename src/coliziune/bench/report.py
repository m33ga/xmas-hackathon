"""Rebuild a transparent report from stored trial records, never from new model calls."""

import json
import random
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

from .runner import trial_records


def f1(row: dict[str, Any]) -> float:
    if row["status"] != "ok":
        return 0.0
    scores = row["line"]["scores"]
    p, r = scores["precision"], scores["recall"]
    return 2 * p * r / (p + r) if p + r else 0.0


def case_interval(rows: list[dict[str, Any]], draws: int = 2000) -> tuple[float, float, float]:
    per_case = defaultdict(list)
    for row in rows:
        per_case[row["case_id"]].append(f1(row))
    means = [statistics.mean(values) for values in per_case.values()]
    if not means:
        return 0.0, 0.0, 0.0
    rng = random.Random(42)
    distribution = sorted(statistics.mean(rng.choices(means, k=len(means))) for _ in range(draws))
    return statistics.mean(means), distribution[int(draws * 0.025)], distribution[int(draws * 0.975) - 1]


def report(directory: Path) -> str:
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    rows = trial_records(directory)
    groups = defaultdict(list)
    for row in rows:
        groups[row["model"], row["mode"]].append(row)
    expected = len(manifest["case_ids"]) * manifest["repeats"]
    lines = [
        "# Benchmark run",
        "",
        f"- Split: {manifest['split']}",
        f"- Golden SHA-256: {manifest['golden_sha256']}",
        f"- Git commit: {manifest['git_commit']}",
        f"- Corpus snapshot: {manifest['corpus_snapshot']}",
        f"- Configured model hardware: {manifest['registry']['hardware']}",
        f"- Runner host: {manifest.get('host_platform', 'not recorded')}",
        f"- Python: {manifest.get('python_version', 'not recorded')}",
        f"- Dirty checkout: {manifest.get('git_dirty', 'not recorded')}",
        f"- Repetitions: {manifest['repeats']}",
        "",
        "| Model | Mode | Completed / planned | Failures | F1 (95% case bootstrap CI) | Median s | P90 s | "
        "Tokens in/out (mean) | Guard rejected / cited |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for model in manifest["models"]:
        for mode in manifest["modes"]:
            group = groups[model, mode]
            if not group:
                lines.append(f"| {model} | {mode} | 0/{expected} | - | pending | - | - | - | - |")
                continue
            successful = [row["line"]["result"] for row in group if row["status"] == "ok"]
            failed = len(group) - len(successful)
            mean, low, high = case_interval(group)
            times = sorted(
                [r["usage"]["seconds"] for r in successful]
                + [r["seconds"] for r in group if r["status"] != "ok"]
            )
            p90 = times[max(0, (9 * len(times) + 9) // 10 - 1)]
            tokens = (
                (
                    f"{statistics.mean(r['usage']['tokens_in'] for r in successful):.0f}/"
                    f"{statistics.mean(r['usage']['tokens_out'] for r in successful):.0f}"
                )
                if successful
                else "-"
            )
            rejected = sum(r["grounding"]["rejected"] for r in successful)
            cited = sum(r["grounding"]["cited"] for r in successful)
            lines.append(
                f"| {model} | {mode} | {len(group)}/{expected} | {failed} | "
                f"{mean:.3f} [{low:.3f}, {high:.3f}] | "
                f"{statistics.median(times):.2f} | {p90:.2f} | {tokens} | {rejected}/{cited} |"
            )
    lines += [
        "",
        "Incomplete rows are provisional. Model output failures count as F1 zero; "
        "infrastructure failures leave the matrix incomplete. "
        "The guard rejection count is not a complete independent invalid-citation audit. "
        "Memory, energy, tokenizer efficiency and hardware costs are not inferred "
        "and require measured telemetry. "
        "Smoke results and scripted models are engineering checks, not claims of real-model quality.",
        "",
    ]
    return "\n".join(lines)
