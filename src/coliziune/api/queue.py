"""The review queue (`review` table): one GPU, so reviews run one at a time, most urgent first.

Priorities: 0 for manual proposals, which a person is waiting for; 10 for bills, reviewed overnight.
The worker takes the queued review with the lowest priority number, oldest first. Bills are queued by
a sweep over stored change sets, so the bill sync does not need to know about reviews.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb

from coliziune.contracts import ChangeSet, ModelRegistry, ReviewResult
from coliziune.contracts.review import Mode
from coliziune.db.runs import record_run
from coliziune.harness.errors import ModelUnavailable, NotReviewable, ReviewFailed, ServiceUnavailable
from coliziune.harness.review import DEFAULT_TOOL_BUDGET, run_review

log = logging.getLogger(__name__)

MANUAL_PRIORITY = 0
BILL_PRIORITY = 10
DEFAULT_MODE: Mode = "harness"


@dataclass(frozen=True)
class QueuedReview:
    id: UUID
    change_set_id: str
    revision: int
    model: str
    mode: Mode
    priority: int
    tool_budget: int


@dataclass(frozen=True)
class ReviewRow:
    """A review as the API shows it: its status, and the contract 7 result once done."""

    id: UUID
    change_set_id: str
    revision: int
    model: str
    mode: str
    status: str
    created_at: datetime
    finished_at: datetime | None
    error: str | None
    result: ReviewResult | None
    latest_revision: int
    """The newest revision of the change set; a review of an older one is superseded."""

    @property
    def superseded(self) -> bool:
        return self.revision < self.latest_revision


class UnknownChangeSet(LookupError):
    """No stored change set with that id and revision."""


def enqueue(
    conn: psycopg.Connection,
    change_set_id: str,
    revision: int | None,
    model: str,
    mode: Mode = DEFAULT_MODE,
    *,
    priority: int = MANUAL_PRIORITY,
    tool_budget: int = DEFAULT_TOOL_BUDGET,
) -> UUID:
    """Queue a review of a stored revision (the latest when `revision` is None). The caller commits."""
    row = conn.execute(
        "select revision from change_set where id = %s and (%s::int is null or revision = %s)"
        " order by revision desc limit 1",
        (change_set_id, revision, revision),
    ).fetchone()
    if row is None:
        raise UnknownChangeSet(f"no change set {change_set_id!r} revision {revision or 'latest'}")
    review_id = uuid4()
    conn.execute(
        "insert into review (id, change_set_id, revision, model, mode, priority, tool_budget, status,"
        " created_at) values (%s, %s, %s, %s, %s, %s, %s, 'queued', now())",
        (review_id, change_set_id, row[0], model, mode, priority, tool_budget),
    )
    log.info("queued review %s of %s revision %d (%s, %s)", review_id, change_set_id, row[0], model, mode)
    return review_id


def enqueue_unreviewed_bills(conn: psycopg.Connection, model: str, mode: Mode = DEFAULT_MODE) -> int:
    """Queue a review for every reviewable bill revision that has none yet. The caller commits."""
    rows = conn.execute(
        "select c.id, c.revision from change_set c"
        " where c.bill_id is not null and c.body->>'status' = 'reviewable'"
        " and not exists (select 1 from review r where r.change_set_id = c.id and r.revision = c.revision)"
        " order by c.created_at"
    ).fetchall()
    for change_set_id, revision in rows:
        enqueue(conn, change_set_id, revision, model, mode, priority=BILL_PRIORITY)
    return len(rows)


def claim_next(
    conn: psycopg.Connection, max_priority: int | None = None, skip_models: Sequence[str] = ()
) -> QueuedReview | None:
    """Mark the most urgent queued review as running and return it, or None when there is none.

    Reviews for `skip_models` (models found down in this pass) are left in the queue.
    """
    with conn.transaction():
        row = conn.execute(
            "update review set status = 'running', started_at = now() where id = ("
            "  select id from review where status = 'queued' and (%s::int is null or priority <= %s)"
            "  and model <> all(%s)"
            "  order by priority, created_at for update skip locked limit 1"
            ") returning id, change_set_id, revision, model, mode, priority, tool_budget",
            (max_priority, max_priority, list(skip_models)),
        ).fetchone()
    return QueuedReview(*row) if row else None


def requeue_interrupted(conn: psycopg.Connection) -> int:
    """Put reviews left running by a stopped worker back in the queue. Only one worker runs at a time."""
    with conn.transaction():
        cursor = conn.execute(
            "update review set status = 'queued', started_at = null where status = 'running'"
        )
    return cursor.rowcount


def get_review(conn: psycopg.Connection, review_id: UUID) -> ReviewRow | None:
    row = conn.execute(
        "select r.id, r.change_set_id, r.revision, r.model, r.mode, r.status, r.created_at, r.finished_at,"
        " r.error, r.result, (select max(c.revision) from change_set c where c.id = r.change_set_id)"
        " from review r where r.id = %s",
        (review_id,),
    ).fetchone()
    if row is None:
        return None
    result = ReviewResult.model_validate(row[9]) if row[9] is not None else None
    return ReviewRow(*row[:9], result=result, latest_revision=row[10])


def _load_change_set(conn: psycopg.Connection, change_set_id: str, revision: int) -> ChangeSet:
    row = conn.execute(
        "select body from change_set where id = %s and revision = %s", (change_set_id, revision)
    ).fetchone()
    if row is None:
        raise UnknownChangeSet(f"no change set {change_set_id!r} revision {revision}")
    return ChangeSet.model_validate(row[0])


def _set(
    conn: psycopg.Connection, review_id: UUID, status: str, *, result: Any = None, error: str | None = None
):
    with conn.transaction():
        conn.execute(
            "update review set status = %s, result = %s, error = %s, finished_at = now() where id = %s",
            (status, Jsonb(result) if result is not None else None, error, review_id),
        )


def _fail(conn: psycopg.Connection, job: QueuedReview, message: str) -> str:
    _set(conn, job.id, "failed", error=message)
    log.warning("review %s failed: %s", job.id, message)
    return "failed"


def run_one(conn: psycopg.Connection, job: QueuedReview, registry: ModelRegistry) -> str:
    """Run one claimed review and store its outcome: 'done', 'failed', or 'requeued' when a server is down."""
    try:
        change_set = _load_change_set(conn, job.change_set_id, job.revision)
        entry = registry.get(job.model)
        result = run_review(
            change_set, entry, job.mode, hardware=registry.hardware, tool_budget=job.tool_budget
        )
    except ServiceUnavailable:
        # The model or tool server is down: nothing is wrong with the review itself, so it waits.
        with conn.transaction():
            conn.execute("update review set status = 'queued', started_at = null where id = %s", (job.id,))
        raise
    except (UnknownChangeSet, NotReviewable, ReviewFailed, NotImplementedError) as error:
        return _fail(conn, job, str(error))
    except KeyError:
        return _fail(conn, job, f"no model {job.model!r} in the registry")
    except Exception as error:  # a bug or bad stored data must not stop the queue or loop forever
        log.exception("review %s crashed", job.id)
        return _fail(conn, job, f"{type(error).__name__}: {error}")
    result = result.model_copy(update={"review_id": job.id})
    _set(conn, job.id, "done", result=result.model_dump(mode="json"))
    log.info("review %s done: %d findings, risk %d", job.id, len(result.findings), result.risk_score)
    return "done"


def work(
    conn: psycopg.Connection,
    registry: ModelRegistry,
    *,
    max_priority: int | None = None,
    limit: int | None = None,
) -> dict[str, int]:
    """Run queued reviews until the queue is empty or `limit` is reached; logged as a `review-queue` run.

    Needs an autocommit connection. When the tool server is down it leaves the review queued and raises
    ServiceUnavailable, which the run log records. When one model is down, its reviews stay queued and the
    reviews of other models still run; the pass then raises that model's ModelUnavailable.
    """
    stats = {"done": 0, "failed": 0}
    down: dict[str, ModelUnavailable] = {}
    with record_run(conn, "review-queue") as run:
        run.stats = stats
        stats["requeued"] = requeue_interrupted(conn)
        while limit is None or stats["done"] + stats["failed"] < limit:
            job = claim_next(conn, max_priority, skip_models=list(down))
            if job is None:
                break
            try:
                stats[run_one(conn, job, registry)] += 1
            except ModelUnavailable as error:  # run_one put it back in the queue
                down[job.model] = error
        if down:
            raise next(iter(down.values()))
    return stats


def has_queued(conn: psycopg.Connection, max_priority: int | None = None) -> bool:
    row = conn.execute(
        "select exists (select 1 from review"
        " where status = 'queued' and (%s::int is null or priority <= %s))",
        (max_priority, max_priority),
    ).fetchone()
    return bool(row and row[0])
