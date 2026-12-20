"""The benchmark runner: models by modes by cases (by repeats), resumable, one folder per run.

`bench/runs/{run_id}/`:
- `meta.json`: what the run is (golden set and corpus hashes, models with their registry entries, modes,
  split, repeats, git commit, hardware). Written once; a resumed run must match it.
- `results.jsonl`: one `RunResultLine` (contract 10) per case, model, mode and repeat, appended as each
  review ends, so an interrupted run resumes where it stopped.

Reviews go through `coliziune.harness.review`, the same code the API uses. The tool server is reached
over MCP, also for scoring: a citation is real when `get_provision` on its provision, as of its date,
answers with that very version. The tool server must serve the change sets of the cases, as it serves a
stored bill in production, so the harness can `run_checks` them: `coliziune tools serve --benchmark FILE`
holds them in memory over either corpus (never the expected answers). A run with rag or harness mode
refuses to start when the tool server does not serve every case's change set as it is in the golden set.
"""

import asyncio
import json
import logging
import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic_ai.mcp import MCPToolset

from coliziune.bench.corpus import file_sha256
from coliziune.bench.golden import SplitChoice, golden_sha256, load_golden, select, subset
from coliziune.bench.gpu import GpuMonitor
from coliziune.bench.scoring import score
from coliziune.contracts import ChangeSet, Finding, GoldenCase, ModelEntry, ModelRegistry, RunResultLine
from coliziune.contracts.ids import VERSION_ID_RE
from coliziune.contracts.review import Mode
from coliziune.harness.errors import ReviewFailed, ServiceUnavailable
from coliziune.harness.results import as_list
from coliziune.harness.review import DEFAULT_TOOL_BUDGET, review

log = logging.getLogger(__name__)

RUNS_DIR = Path("bench/runs")
META = "meta.json"
RESULTS = "results.jsonl"
CHECKS = "checks.json"
"""The rule check findings of each case (`run_checks`), the same for every model: `{case id: [finding]}`.
A harness review merges a check finding and the model's finding of the same kind and target into one, so
the report reads what the checks found alone from here, not from the delivered review."""

ToolsetFactory = Callable[[], MCPToolset]


@dataclass
class RunPlan:
    run_dir: Path
    golden: Path
    models: list[ModelEntry]
    modes: list[Mode]
    split: SplitChoice = "test"
    repeats: int = 1
    tool_budget: int = DEFAULT_TOOL_BUDGET
    corpus: Path | None = None
    tools: str = ""
    hardware: str = ""
    shard_index: int = 0
    shard_count: int = 1
    subset: tuple[int, int] | None = None
    """(cases with findings, clean cases): run only those, picked by `golden.subset`."""
    extra_meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class RunSummary:
    done: int = 0
    skipped: int = 0
    failed: int = 0


class RunMismatch(ValueError):
    """The run folder holds a run of another golden set, corpus or matrix."""


def shard(cases: Sequence[GoldenCase], index: int, count: int) -> list[GoldenCase]:
    """Every `count`-th case from `index`, in id order: disjoint shards that together cover the cases, so
    two machines can share one model's matrix (`bench report` joins their runs)."""
    if not 0 <= index < count:
        raise ValueError(f"shard index {index} is not in 0..{count - 1}")
    return sorted(cases, key=lambda case: case.id)[index::count]


def run_key(line: RunResultLine) -> tuple[str, str, str, int]:
    return (line.case_id, line.model, line.mode, line.repeat)


async def record_checks(run_dir: Path, cases: Sequence[GoldenCase], toolset_factory: ToolsetFactory) -> None:
    """Add the rule check findings of the cases not yet in `checks.json` (deterministic, no model)."""
    stored = read_checks(run_dir)
    missing = [case for case in cases if case.id not in stored]
    if not missing:
        return
    toolset = toolset_factory()
    async with toolset:
        for case in missing:
            raw = await toolset.direct_call_tool("run_checks", {"change_set_id": case.change_set.id})
            items = as_list(raw)
            stored[case.id] = [Finding.model_validate(item).model_dump(mode="json") for item in items]
    text = json.dumps(dict(sorted(stored.items())), ensure_ascii=False, indent=1) + "\n"
    (run_dir / CHECKS).write_text(text, encoding="utf-8", newline="\n")


def read_checks(run_dir: Path) -> dict[str, list[Any]]:
    path = run_dir / CHECKS
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def read_results(run_dir: Path) -> list[RunResultLine]:
    path = run_dir / RESULTS
    if not path.is_file():
        return []
    lines = []
    for text in path.read_text(encoding="utf-8").splitlines():
        if text.strip():
            lines.append(RunResultLine.model_validate_json(text))
    return lines


def read_meta(run_dir: Path) -> dict[str, Any]:
    return json.loads((run_dir / META).read_text(encoding="utf-8"))


def git_commit() -> str | None:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, timeout=10
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return commit + ("-dirty" if dirty else "")


def main_commit() -> str | None:
    """The commit of origin/main the checkout is based on (git merge-base), when there is one."""
    try:
        return subprocess.run(
            ["git", "merge-base", "HEAD", "origin/main"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def _meta(plan: RunPlan) -> dict[str, Any]:
    return {
        "run_id": plan.run_dir.name,
        "golden": plan.golden.as_posix(),
        "golden_sha256": golden_sha256(plan.golden),
        "corpus": plan.corpus.as_posix() if plan.corpus else None,
        "corpus_sha256": file_sha256(plan.corpus) if plan.corpus else None,
        "tools": plan.tools,
        "split": plan.split,
        "shard": f"{plan.shard_index}/{plan.shard_count}",
        "subset": list(plan.subset) if plan.subset else None,
        "repeats": plan.repeats,
        "modes": list(plan.modes),
        "models": [entry.model_dump(mode="json") for entry in plan.models],
        "tool_budget": plan.tool_budget,
        "hardware": plan.hardware,
        "git_commit": git_commit(),
        "main_commit": main_commit(),
        "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        **plan.extra_meta,
    }


def _check_meta(plan: RunPlan) -> None:
    """Write `meta.json` for a new run; for a resumed one, check it is the same run."""
    path = plan.run_dir / META
    fresh = _meta(plan)
    if not path.is_file():
        plan.run_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(fresh, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return
    stored = json.loads(path.read_text(encoding="utf-8"))
    for key in ("golden_sha256", "corpus_sha256", "split", "shard", "subset", "tool_budget"):
        if stored.get(key) != fresh[key]:
            raise RunMismatch(f"{plan.run_dir} was run with {key}={stored.get(key)!r}, now {fresh[key]!r}")
    if stored.get("corpus_fingerprint", fresh.get("corpus_fingerprint")) != fresh.get(
        "corpus_fingerprint", stored.get("corpus_fingerprint")
    ):
        raise RunMismatch(f"{plan.run_dir} was run on another corpus (bench snapshot fingerprint)")
    stored_models = {m["id"]: m for m in stored["models"]}
    for entry in fresh["models"]:
        if entry["id"] in stored_models and stored_models[entry["id"]] != entry:
            raise RunMismatch(f"model {entry['id']!r} has another registry entry than in {plan.run_dir}")
    # A resumed run may add models, modes or repeats: record the union.
    stored["models"] = list({**stored_models, **{m["id"]: m for m in fresh["models"]}}.values())
    stored["modes"] = list(dict.fromkeys([*stored["modes"], *fresh["modes"]]))
    stored["repeats"] = max(stored["repeats"], fresh["repeats"])
    path.write_text(json.dumps(stored, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class CitationChecker:
    """Whether a version id is a version in the corpus, asked over MCP and remembered."""

    def __init__(self, toolset_factory: ToolsetFactory) -> None:
        self._factory = toolset_factory
        self._known: dict[str, bool] = {}

    async def check(self, citations: Sequence[str]) -> None:
        missing = [c for c in dict.fromkeys(citations) if c not in self._known and VERSION_ID_RE.fullmatch(c)]
        if not missing:
            return
        toolset = self._factory()
        async with toolset:
            for version in missing:
                provision, valid_from = version.rsplit("@", 1)
                try:
                    view = await toolset.direct_call_tool(
                        "get_provision", {"id": provision, "as_of": valid_from}
                    )
                except Exception:
                    self._known[version] = False
                    continue
                self._known[version] = isinstance(view, dict) and view.get("version") == version

    def __call__(self, version: str) -> bool:
        return self._known.get(version, False)


async def run(
    plan: RunPlan,
    toolset_factory: ToolsetFactory,
    progress: Callable[[str], None] = print,
) -> RunSummary:
    """Run every missing (case, model, mode, repeat) of the plan. Stops on a service outage."""
    selected = select(load_golden(plan.golden), plan.split)
    if plan.subset:
        selected = subset(selected, *plan.subset)
    cases = shard(selected, plan.shard_index, plan.shard_count)
    if not cases:
        raise ValueError(f"no {plan.split} cases in {plan.golden} in shard {plan.shard_index}")
    if any(mode != "bare" for mode in plan.modes):
        served = await served_change_sets(toolset_factory, [case.change_set for case in cases])
        if served < len(cases):
            raise RunMismatch(
                f"the tool server serves {served} of {len(cases)} case change sets as in {plan.golden}; "
                f"start it with `coliziune tools serve --benchmark {plan.golden.as_posix()}`"
            )
    _check_meta(plan)
    if "harness" in plan.modes:
        await record_checks(plan.run_dir, cases, toolset_factory)
    done = {run_key(line) for line in read_results(plan.run_dir)}
    checker = CitationChecker(toolset_factory)
    commit = git_commit()
    summary = RunSummary()
    total = len(plan.models) * plan.repeats * len(cases) * len(plan.modes)
    position = 0
    started = time.perf_counter()
    with GpuMonitor() as gpu, (plan.run_dir / RESULTS).open("a", encoding="utf-8", newline="\n") as out:
        # Model outermost: LM Studio keeps one model loaded, so each model is loaded once.
        for entry in plan.models:
            for repeat in range(1, plan.repeats + 1):
                for case in cases:
                    for mode in plan.modes:
                        position += 1
                        if (case.id, entry.id, mode, repeat) in done:
                            summary.skipped += 1
                            continue
                        line = await _one(case, entry, mode, repeat, plan, toolset_factory, checker, gpu)
                        line.git_commit = commit
                        out.write(line.model_dump_json() + "\n")
                        out.flush()
                        summary.done += 1
                        summary.failed += line.result is None
                        progress(_progress(position, total, line))
    _add_wall_time(plan.run_dir, time.perf_counter() - started)
    return summary


def _add_wall_time(run_dir: Path, seconds: float) -> None:
    """Add the wall time of this invocation to `meta.json` (`wall_seconds`, summed over resumes)."""
    meta = read_meta(run_dir)
    meta["wall_seconds"] = round(float(meta.get("wall_seconds") or 0.0) + seconds, 1)
    text = json.dumps(meta, ensure_ascii=False, indent=2) + "\n"
    (run_dir / META).write_text(text, encoding="utf-8", newline="\n")


async def _one(
    case: GoldenCase,
    entry: ModelEntry,
    mode: Mode,
    repeat: int,
    plan: RunPlan,
    toolset_factory: ToolsetFactory,
    checker: CitationChecker,
    gpu: GpuMonitor,
) -> RunResultLine:
    started = time.perf_counter()
    result, error = None, None
    try:
        result = await review(
            case.change_set,
            entry,
            mode,
            hardware=plan.hardware,
            toolset=toolset_factory() if mode != "bare" else None,
            tool_budget=plan.tool_budget,
        )
    except ServiceUnavailable:
        raise  # the model or tool server is down: stop, the run resumes later
    except ReviewFailed as failure:
        error = str(failure)[:500]
    measurement = gpu.measure(started, time.perf_counter())
    if result is not None:
        await checker.check([c for f in result.findings for c in f.citations])
    scores = score(case, result, checker)
    return RunResultLine(
        case_id=case.id,
        model=entry.id,
        mode=mode,
        repeat=repeat,
        result=result,
        error=error,
        scores=scores,
        gpu=measurement,
    )


def _progress(position: int, total: int, line: RunResultLine) -> str:
    s = line.scores
    if line.result is None:
        outcome = f"FAILED: {line.error}"
    else:
        outcome = (
            f"tp {s.true_positives} fp {s.false_positives} fn {s.false_negatives} "
            f"citations {s.citations} invalid {s.invalid_citations} {line.result.usage.seconds:.0f}s"
        )
    return f"[{position}/{total}] {line.model} {line.mode} {line.case_id}: {outcome}"


def resolve_models(registry: ModelRegistry, ids: Sequence[str]) -> list[ModelEntry]:
    try:
        return [registry.get(model_id) for model_id in ids]
    except KeyError as error:
        known = ", ".join(entry.id for entry in registry.models)
        raise ValueError(f"model {error.args[0]!r} is not in the model registry ({known})") from None


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def served_change_sets(toolset_factory: ToolsetFactory, change_sets: Sequence[ChangeSet]) -> int:
    """How many of the change sets the tool server answers `get_change_set` with, exactly as given."""
    served = 0
    toolset = toolset_factory()
    async with toolset:
        for change_set in change_sets:
            try:
                found = await toolset.direct_call_tool(
                    "get_change_set", {"id": change_set.id, "revision": change_set.revision}
                )
            except Exception:
                continue
            try:
                served += ChangeSet.model_validate(found) == change_set
            except ValueError:
                continue
    return served


class CorpusToolServer:
    """`coliziune tools serve --fake --corpus FILE --benchmark GOLDEN --http PORT` as a child process."""

    def __init__(
        self,
        corpus: Path,
        golden: Path | None = None,
        port: int | None = None,
        startup_seconds: float = 120,
    ) -> None:
        self.corpus = corpus
        self.golden = golden
        self.port = port or free_port()
        self.url = f"http://127.0.0.1:{self.port}/mcp"
        self._startup = startup_seconds
        self._process: subprocess.Popen[bytes] | None = None

    def __enter__(self) -> "CorpusToolServer":
        command = [sys.executable, "-m", "coliziune", "tools", "serve", "--fake"]
        command += ["--corpus", str(self.corpus)]
        if self.golden is not None:
            command += ["--benchmark", str(self.golden)]
        command += ["--http", str(self.port)]
        env = {**os.environ, "LOG_LEVEL": "WARNING"}
        self._process = subprocess.Popen(
            command, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        deadline = time.monotonic() + self._startup
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                raise RuntimeError(f"the tool server exited with code {self._process.returncode}")
            try:
                asyncio.run(_ping(self.url))
                return self
            except Exception:
                time.sleep(0.5)
        self.__exit__(None, None, None)
        raise RuntimeError(f"the tool server did not answer at {self.url} within {self._startup:.0f} s")

    def __exit__(self, *_: object) -> None:
        if self._process is not None:
            self._process.terminate()
            try:
                self._process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._process.kill()
            self._process = None


async def _ping(url: str) -> None:
    toolset = MCPToolset(url)
    async with toolset:
        await toolset.direct_call_tool("search_text", {"query": "pedeapsa", "limit": 1})
