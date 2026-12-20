"""`docs/benchmark.md` and its charts, from stored runs only (docs/evaluation.md, reproducibility).

Every number here is computed from `bench/runs/{run_id}/results.jsonl` and `meta.json`. Intervals are 95%
percentile bootstrap intervals over cases (`BOOTSTRAP` resamples, fixed seed): a resample draws cases with
replacement and recomputes the metric from the summed counts, so micro-averaged metrics (F1 from summed
true and false positives) keep their definition. Differences between two modes or two models are paired:
both sides use the same resampled cases.
"""

import random
import statistics
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from coliziune.bench.charts import Bar, Group, grouped_bars
from coliziune.bench.golden import load_golden
from coliziune.bench.runner import read_checks, read_meta, read_results
from coliziune.bench.scoring import score
from coliziune.contracts import Finding, GoldenCase, ReviewResult, RunResultLine

BOOTSTRAP = 2000
SEED = 7
MODE_ORDER = ("bare", "rag", "harness")
REST_OF_MACHINE_W = 35.0
"""Assumed draw of the laptop without its GPU (CPU, memory, screen) during a review, in watts."""
ELECTRICITY_MDL_PER_KWH = 3.3
"""Assumed electricity price in Moldova, MDL per kWh (household tariff order of magnitude)."""


@dataclass
class Counts:
    """What one case contributes to a cell; summed over repeats."""

    tp: int = 0
    fp: int = 0
    fn: int = 0
    clean: int = 0
    alarms: int = 0
    cited: int = 0
    invalid: int = 0
    delivered: int = 0
    delivered_invalid: int = 0
    affected_hit: float = 0.0
    affected_cases: int = 0
    findings: int = 0
    cited_findings: int = 0
    lines: int = 0
    failures: int = 0

    def add(self, line: RunResultLine) -> None:
        s = line.scores
        self.tp += s.true_positives
        self.fp += s.false_positives
        self.fn += s.false_negatives
        if s.false_alarm is not None:
            self.clean += 1
            self.alarms += s.false_alarm
        self.cited += s.citations
        self.invalid += s.invalid_citations
        self.delivered += s.delivered_citations
        self.delivered_invalid += s.delivered_invalid
        if s.affected_recall is not None:
            self.affected_hit += s.affected_recall
            self.affected_cases += 1
        if line.result is not None:
            self.findings += len(line.result.findings)
            self.cited_findings += sum(1 for f in line.result.findings if f.citations)
        self.lines += 1
        self.failures += line.result is None


def _sum(counts: Iterable[Counts]) -> Counts:
    total = Counts()
    for c in counts:
        for name in total.__dataclass_fields__:
            setattr(total, name, getattr(total, name) + getattr(c, name))
    return total


def _ratio(num: float, den: float) -> float | None:
    return num / den if den else None


METRICS: dict[str, Callable[[Counts], float | None]] = {
    "f1": lambda c: _ratio(2 * c.tp, 2 * c.tp + c.fp + c.fn),
    "precision": lambda c: _ratio(c.tp, c.tp + c.fp),
    "recall": lambda c: _ratio(c.tp, c.tp + c.fn),
    "false_alarm_rate": lambda c: _ratio(c.alarms, c.clean),
    "invalid_citation_rate": lambda c: _ratio(c.invalid, c.cited),
    "delivered_invalid_rate": lambda c: _ratio(c.delivered_invalid, c.delivered),
    "affected_recall": lambda c: _ratio(c.affected_hit, c.affected_cases),
    "failure_rate": lambda c: _ratio(c.failures, c.lines),
    "cited_findings_rate": lambda c: _ratio(c.cited_findings, c.findings),
    "valid_citation_rate": lambda c: None if not c.cited else 1 - c.invalid / c.cited,
}


@dataclass(frozen=True)
class Estimate:
    value: float | None
    low: float | None
    high: float | None

    def fmt(self, percent: bool = False, digits: int = 2) -> str:
        if self.value is None:
            return "-"
        if percent:
            body = f"{self.value * 100:.0f}%"
            if self.low is not None and self.high is not None:
                body += f" [{self.low * 100:.0f}, {self.high * 100:.0f}]"
            return body
        body = f"{self.value:.{digits}f}"
        if self.low is not None and self.high is not None:
            body += f" [{self.low:.{digits}f}, {self.high:.{digits}f}]"
        return body


def _percentiles(values: list[float]) -> tuple[float | None, float | None]:
    if not values:
        return None, None
    values = sorted(values)
    return values[int(0.025 * (len(values) - 1))], values[int(0.975 * (len(values) - 1))]


def bootstrap(
    per_case: Sequence[dict[str, Counts]],
    metric: Callable[[Counts], float | None],
    combine: Callable[[list[float | None]], float | None] = lambda xs: xs[0],
    resamples: int = BOOTSTRAP,
    seed: int = SEED,
) -> Estimate:
    """`per_case[i][side]` holds case i's counts for each side (one side, or two for a paired difference)."""
    sides = list(per_case[0].keys()) if per_case else []

    def evaluate(sample: Sequence[dict[str, Counts]]) -> float | None:
        values = [metric(_sum(case[side] for case in sample)) for side in sides]
        return combine(values)

    point = evaluate(per_case)
    rng = random.Random(seed)
    draws = []
    for _ in range(resamples if per_case else 0):
        value = evaluate([per_case[rng.randrange(len(per_case))] for _ in per_case])
        if value is not None:
            draws.append(value)
    low, high = _percentiles(draws)
    return Estimate(point, low, high)


def _difference(values: list[float | None]) -> float | None:
    a, b = values
    return None if a is None or b is None else a - b


@dataclass
class Cell:
    model: str
    mode: str
    lines: list[RunResultLine] = field(default_factory=list)

    def per_case(self) -> dict[str, Counts]:
        counts: dict[str, Counts] = defaultdict(Counts)
        for line in self.lines:
            counts[line.case_id].add(line)
        return dict(counts)

    def estimate(self, metric: str) -> Estimate:
        per_case = self.per_case()
        return bootstrap([{"x": c} for c in per_case.values()], METRICS[metric])

    def usage(self, field_name: str) -> list[float]:
        return [
            float(getattr(line.result.usage, field_name)) for line in self.lines if line.result is not None
        ]

    def energy(self) -> list[float]:
        return [line.gpu.energy_wh for line in self.lines if line.gpu is not None]

    def peak_memory(self) -> int | None:
        peaks = [line.gpu.peak_memory_mib for line in self.lines if line.gpu is not None]
        return max(peaks) if peaks else None


def by_source(
    cell: Cell, cases: dict[str, GoldenCase], source: str, checks: dict[str, list[Finding]] | None = None
) -> Cell:
    """The cell rescored on one part of the harness, to show which part found what. `check`: the rule check
    findings of the case alone (`checks.json`, the same for every model). `model`: what the model adds, the
    delivered findings of a kind and target no check found. The harness merges a check finding and the
    model's copy into one, so the delivered `source` cannot split them. Citations are not rescored."""
    lines = []
    for line in cell.lines:
        case = cases.get(line.case_id)
        if case is None:
            continue
        result = line.result
        stored = (checks or {}).get(line.case_id)
        if source == "check" and stored is not None:
            result = (result or _empty(line, case)).model_copy(update={"findings": stored})
        elif result is not None:
            if stored is not None:
                found = {(f.kind, f.target) for f in stored}
                kept = [f for f in result.findings if (f.kind, f.target) not in found]
            else:
                kept = [f for f in result.findings if f.source == source]
            result = result.model_copy(update={"findings": kept})
        lines.append(line.model_copy(update={"scores": score(case, result, lambda _: True)}))
    return Cell(cell.model, f"{cell.mode} ({source})", lines)


def _empty(line: RunResultLine, case: GoldenCase) -> ReviewResult:
    """A review with nothing in it, to hold the rule check findings of a case whose review failed."""
    return ReviewResult.model_validate(
        {
            "review_id": "00000000-0000-4000-8000-000000000000",
            "change_set_id": case.change_set.id,
            "revision": case.change_set.revision,
            "model": line.model,
            "mode": line.mode,
            "findings": [],
            "affected": [],
            "risk_score": 0,
            "grounding": {"retrieved": 0, "cited": 0, "rejected": 0, "dropped": 0},
            "usage": {"tokens_in": 0, "tokens_out": 0, "tool_calls": 0, "seconds": 0},
            "hardware": "",
            "finished_at": "2000-01-01T00:00:00Z",
        }
    )


def paired(a: Cell, b: Cell, metric: str) -> Estimate:
    """Metric of `a` minus metric of `b` over the cases both have, paired bootstrap."""
    ca, cb = a.per_case(), b.per_case()
    common = sorted(set(ca) & set(cb))
    return bootstrap([{"a": ca[k], "b": cb[k]} for k in common], METRICS[metric], _difference)


@dataclass
class Report:
    meta: list[dict[str, Any]]
    cells: dict[tuple[str, str], Cell]
    models: list[str]
    modes: list[str]
    cases: dict[str, GoldenCase]
    checks: dict[str, list[Finding]] = field(default_factory=dict)


def load(run_dirs: Sequence[Path], order: Sequence[str] = ()) -> Report:
    """The stored runs; `order` lists model ids to report first, in that order (the first is the baseline
    of the model switch section), and leaves out the others when given."""
    metas, cells = [], {}
    seen: set[tuple[str, str, str, int]] = set()
    for run_dir in run_dirs:
        meta = read_meta(run_dir)
        if metas:
            for key in ("golden_sha256", "corpus_sha256", "split", "tool_budget", "corpus_fingerprint"):
                if meta.get(key) != metas[0].get(key):
                    raise ValueError(f"{run_dir} differs from {metas[0]['run_id']} in {key}")
        metas.append(meta)
        for line in read_results(run_dir):
            key = (line.case_id, line.model, line.mode, line.repeat)
            if key in seen:
                raise ValueError(f"{run_dir} repeats {key} of another run")
            seen.add(key)
            cells.setdefault((line.model, line.mode), Cell(line.model, line.mode)).lines.append(line)
    models = list(dict.fromkeys(m["id"] for meta in metas for m in meta["models"] if _has(cells, m["id"])))
    if order:
        unknown = [m for m in order if m not in models]
        if unknown:
            raise ValueError(f"no stored results for {', '.join(unknown)}")
        models = list(order)
    modes = [mode for mode in MODE_ORDER if any(key[1] == mode for key in cells)]
    cases: dict[str, GoldenCase] = {}
    for meta in metas:
        path = Path(meta["golden"])
        if path.is_file():
            cases.update({case.id: case for case in load_golden(path)})
    checks = {
        case_id: [Finding.model_validate(f) for f in findings]
        for run_dir in run_dirs
        for case_id, findings in read_checks(run_dir).items()
    }
    return Report(metas, cells, models, modes, cases, checks)


def _commit_cells(report: "Report") -> list[tuple[str, Cell]]:
    """Each cell with the commit its run started with, for lines written before commits were recorded."""
    by_model = {m["id"]: str(meta.get("git_commit")) for meta in report.meta for m in meta["models"]}
    return [(by_model.get(cell.model, "unknown"), cell) for cell in report.cells.values()]


def _has(cells: dict[tuple[str, str], Cell], model: str) -> bool:
    return any(key[0] == model for key in cells)


def _median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


def _p90(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(0.9 * (len(ordered) - 1)))]


def _mean(values: list[float]) -> float | None:
    return statistics.fmean(values) if values else None


def _num(value: float | None, digits: int = 0) -> str:
    return "-" if value is None else f"{value:,.{digits}f}"


def headline(report: Report) -> str:
    """The headline table as plain text, for the terminal."""
    rows = [
        (
            "model",
            "mode",
            "F1",
            "precision",
            "recall",
            "false alarms",
            "valid citations",
            "cited",
            "failed",
            "median s",
        )
    ]
    for model in report.models:
        for mode in report.modes:
            cell = report.cells.get((model, mode))
            if cell is None:
                continue
            rows.append(
                (
                    model,
                    mode,
                    cell.estimate("f1").fmt(),
                    cell.estimate("precision").fmt(),
                    cell.estimate("recall").fmt(),
                    cell.estimate("false_alarm_rate").fmt(True),
                    cell.estimate("valid_citation_rate").fmt(True),
                    cell.estimate("cited_findings_rate").fmt(True),
                    f"{sum(line.result is None for line in cell.lines)}/{len(cell.lines)}",
                    _num(_median(cell.usage("seconds"))),
                )
            )
    widths = [max(len(str(row[i])) for row in rows) for i in range(len(rows[0]))]
    return "\n".join("  ".join(str(v).ljust(w) for v, w in zip(row, widths, strict=True)) for row in rows)


def render(report: Report, charts_dir: Path, charts_link: str) -> str:
    """The Markdown report; writes the SVG charts into `charts_dir` (linked as `charts_link/...`)."""
    out: list[str] = []
    add = out.append
    first = report.meta[0] if report.meta else {}
    entries = {m["id"]: m for meta in report.meta for m in meta["models"]}
    case_ids = sorted({line.case_id for cell in report.cells.values() for line in cell.lines})
    golden_cases = [report.cases[c] for c in case_ids if c in report.cases]
    tags = _tag_counts(golden_cases)

    add("# Benchmark")
    add("")
    add(
        "Generated by `coliziune bench report` from the stored runs listed below; do not edit by hand. "
        "Method: [evaluation.md](evaluation.md). Intervals are 95% bootstrap intervals over cases."
    )
    add("")
    add("## Setup")
    add("")
    add("| | |")
    add("|---|---|")
    add(f"| Runs | {', '.join('`bench/runs/' + m['run_id'] + '`' for m in report.meta)} |")
    add(
        f"| Golden set | `{first.get('golden')}`, split `{first.get('split')}`, "
        f"sha256 `{_short(first.get('golden_sha256'))}` |"
    )
    add(
        f"| Cases | {len(case_ids)}: "
        + ", ".join(f"{count} {tag}" for tag, count in tags.items())
        + f" ({sum(1 for c in golden_cases if not c.expected.findings)} clean) |"
    )
    add(f"| Corpus | `{first.get('corpus')}`, sha256 `{_short(first.get('corpus_sha256'))}` |")
    add(
        f"| Repeats | {max((m.get('repeats', 1) for m in report.meta), default=1)} per case, model and mode |"
    )
    if first.get("subset"):
        with_findings, clean = first["subset"]
        add(
            f"| Case subset | The first {with_findings} cases with expected findings and the first {clean} "
            f"clean cases of the split, in SHA-256 order of their ids (fixed before running) |"
        )
    add(f"| Tool budget | {first.get('tool_budget')} model tool calls in harness mode |")
    walls = [m.get("wall_seconds") for m in report.meta if m.get("wall_seconds")]
    if walls:
        add(f"| Wall time | {sum(walls) / 60:.1f} minutes for every review of these runs |")
    add(f"| Hardware | {first.get('hardware')} |")
    commits = sorted(
        {line.git_commit or meta_commit for meta_commit, cell in _commit_cells(report) for line in cell.lines}
    )
    add(f"| Code | {', '.join('`' + c + '`' for c in commits)} (each review records its commit) |")
    bases = sorted({str(m.get("main_commit")) for m in report.meta if m.get("main_commit")})
    if bases:
        add(f"| Based on main | {', '.join('`' + b + '`' for b in bases)} |")
    for key in ("lm_studio", "notes"):
        if first.get(key):
            add(f"| {key.replace('_', ' ').title()} | {first[key]} |")
    add("")
    add("| Model id | Served model | Tool calling | Context | Temperature | Notes |")
    add("|---|---|---|---|---|---|")
    for model in report.models:
        e = entries[model]
        notes = " ".join(str(e.get("notes") or "").split())
        add(
            f"| `{model}` | `{e['model']}` | {e['tool_calling']} | {e['context']} | {e['temperature']} "
            f"| {notes} |"
        )
    add("")

    add("## Results per model and mode")
    add("")
    add(
        "Findings are scored on kind and target for the kinds the golden set labels (`broken_reference`, "
        "`category_change`, `limitation_change`); see [evaluation.md](evaluation.md#metrics). "
        "False alarms: clean cases with any such finding. Invalid citations: citations the model wrote that "
        "are malformed, not in the corpus or (harness) rejected by the grounding guard. Delivered: invalid "
        "citations left in the review the user gets."
    )
    add("")
    add(
        "| Model | Mode | F1 | Precision | Recall | False alarms | Invalid citations | Delivered invalid "
        "| Findings with citations | Affected recall | Failed | Seconds (median / p90) "
        "| Tokens in / out | Wh (GPU) |"
    )
    add("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for model in report.models:
        for mode in report.modes:
            cell = report.cells.get((model, mode))
            if cell is None:
                continue
            seconds = cell.usage("seconds")
            add(
                f"| `{model}` | {mode} | {cell.estimate('f1').fmt()} | {cell.estimate('precision').fmt()} "
                f"| {cell.estimate('recall').fmt()} | {cell.estimate('false_alarm_rate').fmt(True)} "
                f"| {cell.estimate('invalid_citation_rate').fmt(True)} "
                f"| {cell.estimate('delivered_invalid_rate').fmt(True)} "
                f"| {cell.estimate('cited_findings_rate').fmt(True)} "
                f"| {cell.estimate('affected_recall').fmt(True)} "
                f"| {sum(line.result is None for line in cell.lines)}/{len(cell.lines)} "
                f"| {_num(_median(seconds))} / {_num(_p90(seconds))} "
                f"| {_num(_mean(cell.usage('tokens_in')))} / {_num(_mean(cell.usage('tokens_out')))} "
                f"| {_num(_mean(cell.energy()), 2)} |"
            )
    add("")

    add("## Harness against no harness")
    add("")
    add(
        "Paired differences on the same cases: harness minus the other mode. A positive F1 difference "
        "and a negative invalid citation difference favour the harness."
    )
    add("")
    add("| Model | Comparison | F1 | Recall | Precision | False alarms | Invalid citations |")
    add("|---|---|---|---|---|---|---|")
    for model in report.models:
        harness = report.cells.get((model, "harness"))
        for other in ("bare", "rag"):
            base = report.cells.get((model, other))
            if harness is None or base is None:
                continue
            add(
                f"| `{model}` | harness - {other} | {paired(harness, base, 'f1').fmt()} "
                f"| {paired(harness, base, 'recall').fmt()} | {paired(harness, base, 'precision').fmt()} "
                f"| {paired(harness, base, 'false_alarm_rate').fmt()} "
                f"| {paired(harness, base, 'invalid_citation_rate').fmt()} |"
            )
    add("")
    add(f"![F1 by mode]({charts_link}/f1-by-mode.svg)")
    add("")
    add(f"![Recall by mode]({charts_link}/recall-by-mode.svg)")
    add("")
    add(f"![Invalid citations by mode]({charts_link}/invalid-citations-by-mode.svg)")
    add("")
    add(f"![False alarms by mode]({charts_link}/false-alarms-by-mode.svg)")
    add("")

    harness_cells = [report.cells[(m, "harness")] for m in report.models if (m, "harness") in report.cells]
    if harness_cells:
        add("## What the rule checks and the model each find")
        add("")
        add(
            "In harness mode the review holds the findings of the deterministic checks (`run_checks`: broken "
            "references, offence category, limitation period, undefined terms, removed safeguards) and the "
            "findings the model wrote; a check finding and the model's finding of the same kind and target "
            "become one. Rescored on the same cases: the checks alone (recorded per case in `checks.json`, "
            "the same code and result for every model, the part of the score no model choice can change), "
            "and what the model adds (the delivered findings of a kind and target no check found)."
        )
        add("")
        add("| Model | Findings scored | F1 | Precision | Recall | False alarms |")
        add("|---|---|---|---|---|---|")
        for cell in harness_cells:
            for label, part in (
                ("all (as delivered)", cell),
                ("rule checks alone", by_source(cell, report.cases, "check", report.checks)),
                ("what the model adds", by_source(cell, report.cases, "model", report.checks)),
            ):
                add(
                    f"| `{cell.model}` | {label} | {part.estimate('f1').fmt()} "
                    f"| {part.estimate('precision').fmt()} | {part.estimate('recall').fmt()} "
                    f"| {part.estimate('false_alarm_rate').fmt(True)} |"
                )
        add("")

    add("## Recall by kind of case")
    add("")
    add("Share of expected findings found; for clean cases, the share without a false alarm.")
    add("")
    tag_list = list(tags)
    add("| Model | Mode | " + " | ".join(tag_list) + " |")
    add("|---|---|" + "---|" * len(tag_list))
    for model in report.models:
        for mode in report.modes:
            cell = report.cells.get((model, mode))
            if cell is None:
                continue
            row = [_tag_score(cell, report.cases, tag) for tag in tag_list]
            add(f"| `{model}` | {mode} | " + " | ".join(row) + " |")
    add("")

    if len(report.models) >= 2:
        a = report.models[0]
        add("## Switching the model")
        add("")
        add(
            "The harness has no model-specific code or prompt (docs/evaluation.md, fairness). Changing the "
            "model is one line in `config/models.yaml`, or one option per command:"
        )
        add("")
        add("```yaml")
        for b in report.models[1:]:
            add(f"default: {b}   # was: {a}")
        add("```")
        add("")
        add("```")
        add(f"uv run coliziune reviews run --change-set FILE --mode harness --model {report.models[1]}")
        add("```")
        add("")
        add(
            f"Paired differences against `{a}` on the same cases (other model minus `{a}`). "
            "Harness (model adds) rescores harness reviews on the findings no rule check made."
        )
        add("")
        add("| Model | Mode | F1 | Recall | Precision | Invalid citations |")
        add("|---|---|---|---|---|---|")
        for b in report.models[1:]:
            for mode in [*report.modes, "harness (model adds)"]:
                base_mode = mode.split(" ")[0]
                ca, cb = report.cells.get((a, base_mode)), report.cells.get((b, base_mode))
                if ca is None or cb is None:
                    continue
                if mode != base_mode:
                    ca = by_source(ca, report.cases, "model", report.checks)
                    cb = by_source(cb, report.cases, "model", report.checks)
                add(
                    f"| `{b}` | {mode} | {paired(cb, ca, 'f1').fmt()} | {paired(cb, ca, 'recall').fmt()} "
                    f"| {paired(cb, ca, 'precision').fmt()} "
                    f"| {paired(cb, ca, 'invalid_citation_rate').fmt()} |"
                )
        add("")

    add("## Cost on this machine")
    add("")
    add(
        "GPU energy is measured (nvidia-smi power draw, sampled every 250 ms during each review). "
        f"The rest of "
        f"the laptop is not measured: we assume {REST_OF_MACHINE_W:.0f} W for it and an electricity price "
        f"of {ELECTRICITY_MDL_PER_KWH} MDL/kWh. Reviews per day: one review at a time, all day."
    )
    add("")
    add(
        "| Model | Mode | Median s | GPU Wh / review | Mean GPU W | Peak GPU memory MiB "
        "| Machine Wh / review (est.) | MDL / 1000 reviews (est.) | Reviews / day |"
    )
    add("|---|---|---|---|---|---|---|---|---|")
    for model in report.models:
        for mode in report.modes:
            cell = report.cells.get((model, mode))
            if cell is None:
                continue
            seconds = cell.usage("seconds")
            gpu_wh = _mean(cell.energy())
            mean_s = _mean(seconds)
            machine = None if gpu_wh is None or mean_s is None else gpu_wh + REST_OF_MACHINE_W * mean_s / 3600
            powers = [line.gpu.mean_power_w for line in cell.lines if line.gpu is not None]
            add(
                f"| `{model}` | {mode} | {_num(_median(seconds))} | {_num(gpu_wh, 2)} "
                f"| {_num(_mean(powers))} "
                f"| {_num(cell.peak_memory())} | {_num(machine, 2)} "
                f"| {_num(None if machine is None else machine * ELECTRICITY_MDL_PER_KWH, 1)} "
                f"| {_num(None if not mean_s else 86400 / mean_s)} |"
            )
    add("")
    add(
        "A hosted model would be paid per token: multiply the tokens in and out per review (table above) by "
        "its published price. We never send data to one, so no price is measured here."
    )
    add("")

    add("## Claims")
    add("")
    add("| # | Claim | Verdict | Evidence |")
    add("|---|---|---|---|")
    for number, claim, verdict, evidence in claims(report):
        add(f"| {number} | {claim} | **{verdict}** | {evidence} |")
    add("")

    add("## Limits")
    add("")
    harness_seconds = [
        s for (_, mode), cell in report.cells.items() if mode == "harness" for s in cell.usage("seconds")
    ]
    add(
        f"- {len(case_ids)} cases per model and mode, fewer than the 150 the plan targets: a harness review "
        f"takes a median {_num(_median(harness_seconds))} s on this GPU, so the full matrix takes hours. "
        "Intervals are wide; with this few cases the run shows behaviour, not a measured rate."
    )
    failed = [
        f"`{model}` {mode} {sum(line.result is None for line in cell.lines)}/{len(cell.lines)}"
        for (model, mode), cell in report.cells.items()
        if any(line.result is None for line in cell.lines)
    ]
    if failed:
        add(
            "- Reviews with no valid output are scored as reviews with no findings: "
            + ", ".join(failed)
            + ". In harness mode a failed review also drops the rule check findings, "
            "since nothing is delivered."
        )
    add(
        "- Cases are built by script from the corpus (reference graph, art. 16 and art. 60 rules); they test "
        "reference, category and limitation problems, not every kind of legal problem. No person has checked "
        "a sample yet (`checked_by` is empty)."
    )
    tools = str(first.get("tools") or "")
    if tools.startswith("http"):
        served = f"served by the running tool server at `{tools}` (see Notes), the same for rag and harness"
    else:
        served = (
            "served from memory: `search_semantic` there ranks by letter trigrams, a stand-in for bge-m3 "
            "embeddings, the same for rag and harness"
        )
    add(
        "- The corpus is the Criminal Code as republished in 2009 plus the amending laws consolidated "
        f"so far, {served}."
    )
    add(
        "- In harness mode the rule checks (`run_checks`) find most labelled problems by themselves; "
        'the "what the model adds" rows above are the comparison between models.'
    )
    add(
        f"- No large reference model was run (C2), and {len(report.models)} small model(s) instead of "
        "three (C3)."
    )
    add("")

    charts_dir.mkdir(parents=True, exist_ok=True)
    _write_charts(report, charts_dir)
    return "\n".join(out) + "\n"


def claims(report: Report) -> list[tuple[str, str, str, str]]:
    rows = []
    c1_parts, c1_ok = [], []
    for model in report.models:
        harness, bare = report.cells.get((model, "harness")), report.cells.get((model, "bare"))
        if harness is None or bare is None:
            continue
        diff = paired(harness, bare, "f1")
        c1_ok.append(diff.low is not None and diff.low > 0)
        c1_parts.append(f"`{model}`: F1 harness - bare {diff.fmt()}")
    c1 = "held" if c1_ok and all(c1_ok) else ("failed" if c1_ok else "not tested")
    rows.append(("C1", "The harness makes a small model much better", c1, "; ".join(c1_parts) or "-"))
    rows.append(
        (
            "C2",
            "A small model with the harness comes close to a much larger one without it",
            "not tested",
            "No large reference model was run",
        )
    )
    held_models = sum(c1_ok)
    c3 = "not met" if c1_ok else "not tested"
    rows.append(
        (
            "C3",
            "The gain does not depend on one model",
            c3,
            f"C1 holds on {held_models} of {len(c1_ok)} small models from different families; "
            "the claim needs at least three",
        )
    )
    c4_parts, c4_ok = [], []
    for model in report.models:
        harness, bare = report.cells.get((model, "harness")), report.cells.get((model, "bare"))
        if harness is None or bare is None:
            continue
        delivered = harness.estimate("delivered_invalid_rate")
        diff = paired(harness, bare, "invalid_citation_rate")
        part = (
            f"`{model}`: delivered invalid {delivered.fmt(True)}, written invalid harness - bare {diff.fmt()}"
        )
        if diff.high is None:
            c4_parts.append(part + " (no case where both modes wrote citations: not tested)")
            continue
        c4_ok.append(delivered.value in (None, 0.0) and diff.high < 0)
        c4_parts.append(part)
    c4 = "held" if c4_ok and all(c4_ok) else ("failed" if c4_ok else "not tested")
    rows.append(("C4", "The harness removes invented citations", c4, "; ".join(c4_parts) or "-"))
    c5_parts = []
    for model in report.models:
        cell = report.cells.get((model, "harness"))
        if cell is None:
            continue
        c5_parts.append(
            f"`{model}` harness: median {_num(_median(cell.usage('seconds')))} s, "
            f"{_num(_mean(cell.energy()), 2)} GPU Wh, peak {_num(cell.peak_memory())} MiB per review"
        )
    hardware = report.meta[0].get("hardware") if report.meta else ""
    rows.append(
        (
            "C5",
            "It runs on hardware a Moldovan institution can own",
            "held" if c5_parts else "not tested",
            f"Every review ran on {hardware}. " + "; ".join(c5_parts),
        )
    )
    rows.append(
        (
            "C6",
            "Romanian costs more tokens; we measure how much",
            "not tested",
            "Tokenizer efficiency is not measured yet",
        )
    )
    return rows


def _tag_counts(cases: Iterable[GoldenCase]) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for case in cases:
        counts[case.tags[0] if case.tags else case.task] += 1
    return dict(sorted(counts.items()))


def _tag_score(cell: Cell, cases: dict[str, GoldenCase], tag: str) -> str:
    lines = [ln for ln in cell.lines if ln.case_id in cases and (cases[ln.case_id].tags or [""])[0] == tag]
    if not lines:
        return "-"
    clean = [ln for ln in lines if ln.scores.false_alarm is not None]
    if clean:
        return f"{sum(not ln.scores.false_alarm for ln in clean) / len(clean) * 100:.0f}%"
    found = sum(ln.scores.true_positives for ln in lines)
    wanted = found + sum(ln.scores.false_negatives for ln in lines)
    return f"{found / wanted * 100:.0f}%" if wanted else "-"


def _short(value: str | None) -> str:
    return (value or "")[:12]


def _write_charts(report: Report, charts_dir: Path) -> None:
    def groups(metric: str) -> list[Group]:
        result = []
        for mode in report.modes:
            bars = []
            for model in report.models:
                cell = report.cells.get((model, mode))
                estimate = cell.estimate(metric) if cell else Estimate(None, None, None)
                bars.append(Bar(series=model, value=estimate.value, low=estimate.low, high=estimate.high))
            result.append(Group(label=mode, bars=bars))
        return result

    (charts_dir / "f1-by-mode.svg").write_text(
        grouped_bars(
            groups("f1"),
            title="Finding F1 by mode (higher is better)",
            subtitle="Same cases, same prompts; bars are 95% bootstrap intervals",
            percent=False,
        ),
        encoding="utf-8",
        newline="\n",
    )
    (charts_dir / "invalid-citations-by-mode.svg").write_text(
        grouped_bars(
            groups("invalid_citation_rate"),
            title="Invalid citations written by the model (lower is better)",
            subtitle="Malformed, not in the corpus, or rejected by the grounding guard",
            percent=True,
        ),
        encoding="utf-8",
        newline="\n",
    )
    (charts_dir / "recall-by-mode.svg").write_text(
        grouped_bars(
            groups("recall"),
            title="Expected problems found (recall, higher is better)",
            subtitle="Share of the golden findings the review reports; bars are 95% bootstrap intervals",
            percent=True,
        ),
        encoding="utf-8",
        newline="\n",
    )
    (charts_dir / "false-alarms-by-mode.svg").write_text(
        grouped_bars(
            groups("false_alarm_rate"),
            title="False alarms on clean change sets (lower is better)",
            subtitle="Share of clean cases with a reported reference, category or limitation problem",
            percent=True,
        ),
        encoding="utf-8",
        newline="\n",
    )
