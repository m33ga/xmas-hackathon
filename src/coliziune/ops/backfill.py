"""`coliziune ops backfill`: the history of the Criminal Code, without downloading every gazette issue.

The corpus starts from the 2009 republication and replays every amending law since (corpus rebuild). The
laws up to `listed_until` are known from the old State Register's list (`config/backfill/cp.yaml`), so only
the issues that publish them are fetched, one publication day at a time. After that date no list exists,
so the gap up to the stored issues is a date-range sync of the issues that hold a law (`--laws-only`).
Then the corpus is rebuilt and indexed. Every step is a `coliziune` command run like a daily step, so
the run is logged as a `backfill` pipeline_run and can be stopped and run again: stored issues are not
fetched twice.
"""

from datetime import date
from pathlib import Path

import yaml
from pydantic import BaseModel

from coliziune.ops.daily import Schedule, Step

JOB = "backfill"
DEFAULT_LIST = Path("config/backfill/cp.yaml")


class Amendment(BaseModel):
    act: str
    adopted: str
    issue: str
    published_on: date


class AmendmentList(BaseModel):
    act: str
    listed_until: date
    amendments: list[Amendment]


def load_list(path: Path = DEFAULT_LIST) -> AmendmentList:
    with path.open(encoding="utf-8") as handle:
        return AmendmentList.model_validate(yaml.safe_load(handle))


def backfill_schedule(listed: AmendmentList, *, gap: bool = True, gap_until: date | None = None) -> Schedule:
    """One gazette step per publication day of a listed amendment, the gap, then rebuild and index."""
    days = sorted({a.published_on for a in listed.amendments})
    steps = [
        Step(name=f"gazette-{day.isoformat()}", run=f"gazette sync --laws-only --since {day} --until {day}")
        for day in days
    ]
    if gap:
        until = f" --until {gap_until}" if gap_until else ""
        steps.append(
            Step(
                name="gazette-gap",
                run=f"gazette sync --laws-only --since {listed.listed_until}{until}",
                timeout_minutes=600,
            )
        )
    steps += [
        Step(name="corpus", run=f"corpus rebuild --act {listed.act}", timeout_minutes=120),
        Step(name="index", run="corpus index --changed-only", needs=["corpus"], timeout_minutes=240),
    ]
    return Schedule(steps=steps)
