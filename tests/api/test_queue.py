"""The review queue against Postgres, with the fake model over HTTP."""

import json
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from psycopg.types.json import Jsonb

from coliziune.api.queue import (
    BILL_PRIORITY,
    UnknownChangeSet,
    enqueue,
    enqueue_unreviewed_bills,
    get_review,
    work,
)
from coliziune.contracts import ChangeSet, ModelEntry, ModelRegistry
from coliziune.db import apply_migrations, connect
from coliziune.harness.errors import ModelUnavailable
from coliziune.harness.fake_model import start_in_thread

ROOT = Path(__file__).parents[1]
MANUAL = ChangeSet.model_validate_json((ROOT / "harness" / "change_set.json").read_text(encoding="utf-8"))
BILL_ID = UUID("7a1d5c9e-0000-4000-8000-000000000998")
BILL = ChangeSet.model_validate(
    {
        **json.loads((ROOT / "fixtures" / "changesets" / "bill-363-2026.json").read_text(encoding="utf-8")),
        "id": "bill-998-1999",
        "origin": {"kind": "bill", "bill_id": str(BILL_ID)},
    }
)
IDS = [MANUAL.id, BILL.id]

pytestmark = pytest.mark.integration


def entry(model_id: str, url: str) -> ModelEntry:
    return ModelEntry(
        id=model_id, endpoint=url, model="coliziune-fake", tool_calling="native", context=8192, temperature=0
    )


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def registry() -> Iterator[ModelRegistry]:
    model, url = start_in_thread()
    down = f"http://127.0.0.1:{free_port()}/v1"
    yield ModelRegistry(models=[entry("fake", url), entry("down", down)], hardware="test")
    model.shutdown()


@pytest.fixture
def conn() -> Iterator[Any]:
    with connect(autocommit=True) as conn:
        apply_migrations(conn)
        _cleanup(conn)
        others = conn.execute(
            "select count(*) from review where status in ('queued', 'running') and change_set_id <> all(%s)",
            (IDS,),
        ).fetchone()
        if others and others[0]:
            pytest.skip("the database has queued reviews from elsewhere; the worker would take them")
        conn.execute(
            "insert into bill (id, registration_number, registered_on, title, authors, details, content_hash,"
            " updated_at) values (%s, 998, '1999-05-01', 'Proiect de test', '[]', '{}', 'test', now())",
            (BILL_ID,),
        )
        save(conn, MANUAL)
        save(conn, BILL, bill_id=BILL_ID)
        yield conn
        _cleanup(conn)


def save(conn: Any, change_set: ChangeSet, *, bill_id: UUID | None = None) -> None:
    conn.execute(
        "insert into change_set (id, revision, bill_id, body, created_at) values (%s, %s, %s, %s, now())",
        (change_set.id, change_set.revision, bill_id, Jsonb(change_set.model_dump(mode="json"))),
    )


def _cleanup(conn: Any) -> None:
    conn.execute("delete from review where change_set_id = any(%s)", (IDS,))
    conn.execute("delete from change_set where id = any(%s)", (IDS,))
    conn.execute("delete from bill where id = %s", (BILL_ID,))


def status(conn: Any, review_id: UUID) -> str:
    row = get_review(conn, review_id)
    assert row is not None
    return row.status


def test_manual_proposals_go_before_bills(conn, registry):
    bill = enqueue(conn, BILL.id, None, "fake", "bare", priority=BILL_PRIORITY)
    manual = enqueue(conn, MANUAL.id, None, "fake", "bare")
    assert work(conn, registry, limit=1) == {"done": 1, "failed": 0, "requeued": 0}
    assert (status(conn, manual), status(conn, bill)) == ("done", "queued")


def test_done_review_stores_the_contract_result(conn, registry):
    review_id = enqueue(conn, MANUAL.id, None, "fake", "bare")
    work(conn, registry)
    row = get_review(conn, review_id)
    assert row is not None and row.result is not None
    assert row.result.review_id == review_id
    assert (row.result.change_set_id, row.result.mode, row.result.model) == (MANUAL.id, "bare", "fake")
    assert row.finished_at is not None and row.error is None


def test_by_day_only_manual_reviews_run(conn, registry):
    bill = enqueue(conn, BILL.id, None, "fake", "bare", priority=BILL_PRIORITY)
    assert work(conn, registry, max_priority=0)["done"] == 0
    assert status(conn, bill) == "queued"


def test_bill_revisions_are_queued_once(conn):
    assert enqueue_unreviewed_bills(conn, "fake", "bare") == 1
    assert enqueue_unreviewed_bills(conn, "fake", "bare") == 0
    row = conn.execute("select priority, mode from review where change_set_id = %s", (BILL.id,)).fetchone()
    assert row == (BILL_PRIORITY, "bare")


def test_each_revision_gets_its_own_review(conn, registry):
    save(conn, MANUAL.model_copy(update={"revision": 2}))
    latest = enqueue(conn, MANUAL.id, None, "fake", "bare")
    first = enqueue(conn, MANUAL.id, 1, "fake", "bare")
    work(conn, registry)
    revisions = {get_review(conn, r).result.revision for r in (latest, first)}  # type: ignore[union-attr]
    assert revisions == {1, 2}


def test_unknown_change_set_is_refused(conn):
    with pytest.raises(UnknownChangeSet):
        enqueue(conn, MANUAL.id, 9, "fake", "bare")


def test_a_failing_review_does_not_stop_the_queue(conn, registry):
    broken = enqueue(conn, MANUAL.id, None, "no-such-model", "bare")
    fine = enqueue(conn, MANUAL.id, None, "fake", "bare")
    assert work(conn, registry) == {"done": 1, "failed": 1, "requeued": 0}
    row = get_review(conn, broken)
    assert row is not None and row.status == "failed" and "no-such-model" in (row.error or "")
    assert status(conn, fine) == "done"


def test_model_server_down_keeps_the_review_queued(conn, registry):
    waiting = enqueue(conn, MANUAL.id, None, "down", "bare")
    with pytest.raises(ModelUnavailable):
        work(conn, registry)
    assert status(conn, waiting) == "queued"
    error = conn.execute(
        "select error from pipeline_run where job = 'review-queue' order by id desc limit 1"
    ).fetchone()
    assert error is not None and "did not answer" in error[0]
    conn.execute("delete from review where id = %s", (waiting,))


def test_reviews_left_running_are_picked_up_again(conn, registry):
    review_id = enqueue(conn, MANUAL.id, None, "fake", "bare")
    conn.execute("update review set status = 'running', started_at = now() where id = %s", (review_id,))
    assert work(conn, registry) == {"done": 1, "failed": 0, "requeued": 1}


def test_a_model_that_is_down_does_not_hold_up_the_other_models(conn, registry):
    waiting = enqueue(conn, MANUAL.id, None, "down", "bare")  # first in line
    other = enqueue(conn, MANUAL.id, None, "fake", "bare")
    with pytest.raises(ModelUnavailable):
        work(conn, registry)
    assert status(conn, waiting) == "queued"
    assert status(conn, other) == "done"
    conn.execute("delete from review where id = %s", (waiting,))
