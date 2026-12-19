from datetime import datetime
from pathlib import Path

import pytest
import typer

from coliziune.cli import app
from coliziune.ops.daily import (
    Schedule,
    Step,
    StepResult,
    available,
    load_schedule,
    next_run,
    run_daily,
    run_process,
)

CLI = typer.main.get_command(app)


def test_the_shipped_schedule_is_valid():
    names = [step.name for step in load_schedule(Path("config/schedule.yaml")).steps]
    assert names[-1] == "export" and "reviews" in names


def test_available_knows_existing_commands():
    assert available("bills sync", CLI)
    assert available("reviews run-queue --max-priority 0", CLI)
    assert available("gazette sync", CLI)
    assert available("corpus rebuild --act cp", CLI)
    assert not available("corpus does-not-exist", CLI)
    assert not available("reviews", CLI)  # a group, not a command


def test_run_process_runs_a_real_command(tmp_path):
    log = tmp_path / "version.log"
    assert run_process(Step(name="version", run="version"), log) == StepResult("ok")
    assert "$ coliziune version" in log.read_text(encoding="utf-8")
    assert run_process(Step(name="bad", run="reviews queue"), tmp_path / "bad.log").outcome == "failed"


class FakeConn:
    """Stands in for Postgres: record_run only inserts and updates one row."""

    def __init__(self):
        self.statements = []

    def execute(self, sql, params=()):
        self.statements.append((sql, params))
        return self

    def fetchone(self):
        return (1,)


def test_steps_run_in_order_and_failures_block_what_needs_them(tmp_path):
    schedule = Schedule(
        steps=[
            Step(name="corpus", run="corpus does-not-exist"),
            Step(name="index", run="version", needs=["corpus"]),
            Step(name="bills", run="bills sync"),
            Step(name="queue", run="reviews queue-bills", needs=["bills"]),
            Step(name="export", run="ops export"),
        ]
    )
    ran = []

    def runner(step, log):
        ran.append(step.name)
        return StepResult("failed", "exit 1") if step.name == "bills" else StepResult("ok")

    conn = FakeConn()
    results = run_daily(conn, schedule, log_dir=tmp_path, runner=runner, cli=CLI)
    outcomes = {name: r["outcome"] for name, r in results.items()}
    assert outcomes == {
        "corpus": "unavailable",
        "index": "skipped",
        "bills": "failed",
        "queue": "skipped",
        "export": "ok",
    }
    assert ran == ["bills", "export"]
    assert any("failed: bills" in params for _, params in conn.statements)


@pytest.mark.parametrize(
    "now, expected",
    [
        (datetime(2026, 12, 19, 1, 0), datetime(2026, 12, 19, 2, 0)),
        (datetime(2026, 12, 19, 2, 0), datetime(2026, 12, 20, 2, 0)),
    ],
)
def test_next_run_is_the_next_occurrence(now, expected):
    assert next_run("02:00", now) == expected


def test_bills_step_rebuilds_change_sets_after_the_corpus() -> None:
    steps = load_schedule(Path("config/schedule.yaml")).steps
    names = [step.name for step in steps]
    bills = steps[names.index("bills")]
    assert bills.run == "bills sync --rebuild-change-sets"
    assert names.index("corpus") < names.index("bills")
    assert available(bills.run, CLI)
