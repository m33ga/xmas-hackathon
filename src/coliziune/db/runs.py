"""The `pipeline_run` log: one row per job run, with what it read, added and changed, and any error."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import psycopg


@dataclass
class Run:
    """A running job. Fill `stats` as the job goes; set `error` for a run that finished with failures."""

    id: int
    job: str
    stats: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


@contextmanager
def record_run(conn: psycopg.Connection, job: str) -> Iterator[Run]:
    """Write a `pipeline_run` row at the start and complete it at the end, also when the job raises.

    Needs an autocommit connection, so the row stays even when the job's own transactions roll back.
    """
    row = conn.execute(
        "insert into pipeline_run (job, started_at) values (%s, now()) returning id", (job,)
    ).fetchone()
    assert row is not None
    run = Run(id=row[0], job=job)
    try:
        yield run
    except BaseException as error:
        _finish(conn, run, f"{type(error).__name__}: {error}")
        raise
    _finish(conn, run, run.error)


def _finish(conn: psycopg.Connection, run: Run, error: str | None) -> None:
    conn.execute(
        "update pipeline_run set finished_at = now(), stats = %s, error = %s where id = %s",
        (json.dumps(run.stats, ensure_ascii=False), error, run.id),
    )
