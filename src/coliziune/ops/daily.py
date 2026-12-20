"""The daily pipeline: each step is a `coliziune` command in its own process (no in-process scheduling).

Steps come from config/schedule.yaml. The run is logged as a `daily` pipeline_run whose stats give each
step's outcome; each step's own command also writes its own pipeline_run row.
"""

import os
import shlex
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import psycopg
import typer
import yaml
from pydantic import BaseModel, Field

from coliziune.db.runs import record_run

JOB = "daily"
BOOTSTRAP_JOB = "bootstrap"
DEFAULT_SCHEDULE = Path("config/schedule.yaml")
BOOTSTRAP_SCHEDULE = Path("config/bootstrap.yaml")
DEFAULT_LOG_DIR = Path("data/logs")

Outcome = Literal["ok", "failed", "skipped", "unavailable"]


class Step(BaseModel):
    name: str
    run: str = Field(description="A coliziune command line, e.g. 'bills sync'")
    needs: list[str] = Field(default_factory=list)
    timeout_minutes: float = 120


class Schedule(BaseModel):
    steps: list[Step]


def load_schedule(path: Path = DEFAULT_SCHEDULE) -> Schedule:
    with path.open(encoding="utf-8") as handle:
        return Schedule.model_validate(yaml.safe_load(handle))


@dataclass(frozen=True)
class StepResult:
    outcome: Outcome
    detail: str = ""


Runner = Callable[[Step, Path], StepResult]
"""Runs one step and writes its log to the given file."""


def available(command: str, cli: Any) -> bool:
    """Whether the command line names an existing `coliziune` command (WS1 commands may not exist yet).

    Groups are recognised by their `commands` mapping: Typer ships its own copy of click, so its groups
    are not `click.Group` instances.
    """
    node = cli
    for word in shlex.split(command):
        commands = getattr(node, "commands", None)
        if word.startswith("-") or commands is None:
            break
        if word not in commands:
            return False
        node = commands[word]
    return getattr(node, "commands", None) is None


def run_process(step: Step, log: Path) -> StepResult:
    """Run `python -m coliziune <step>` with output to `log`."""
    log.parent.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, "-m", "coliziune", *shlex.split(step.run)]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    with log.open("w", encoding="utf-8") as out:
        out.write(f"$ coliziune {step.run}\n")
        out.flush()
        try:
            code = subprocess.run(
                command, stdout=out, stderr=subprocess.STDOUT, env=env, timeout=step.timeout_minutes * 60
            ).returncode
        except subprocess.TimeoutExpired:
            return StepResult("failed", f"timed out after {step.timeout_minutes:g} min")
    return StepResult("ok") if code == 0 else StepResult("failed", f"exit {code}")


def run_daily(
    conn: psycopg.Connection,
    schedule: Schedule,
    *,
    log_dir: Path = DEFAULT_LOG_DIR,
    runner: Runner = run_process,
    cli: Any = None,
    job: str = JOB,
) -> dict[str, dict[str, str]]:
    """Run every step in order. Returns {step: {outcome, detail, log}}; logged as a `job` pipeline_run."""
    if cli is None:
        from coliziune.cli import app

        cli = typer.main.get_command(app)
    day = log_dir / date.today().isoformat()
    results: dict[str, dict[str, str]] = {}
    with record_run(conn, job) as run:
        run.stats = results
        for step in schedule.steps:
            blocked = [n for n in step.needs if results.get(n, {}).get("outcome") != "ok"]
            log = day / f"{step.name}.log"
            started = time.monotonic()
            if not available(step.run, cli):
                result = StepResult("unavailable", f"no command 'coliziune {step.run}' yet")
            elif blocked:
                result = StepResult("skipped", f"needs {', '.join(blocked)}")
            else:
                result = runner(step, log)
            results[step.name] = {
                "outcome": result.outcome,
                "detail": result.detail,
                "log": str(log),
                "seconds": f"{time.monotonic() - started:.0f}",
            }
        failed = [name for name, r in results.items() if r["outcome"] == "failed"]
        if failed:
            run.error = f"failed: {', '.join(failed)}"
    return results


def next_run(at: str, now: datetime) -> datetime:
    """The next local time `HH:MM` after `now`."""
    hour, minute = (int(part) for part in at.split(":"))
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return candidate if candidate > now else candidate + timedelta(days=1)


def sleep_until(moment: datetime) -> None:
    while (left := (moment - datetime.now()).total_seconds()) > 0:
        time.sleep(min(left, 60))
