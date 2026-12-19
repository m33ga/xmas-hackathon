"""The HTTP API against Postgres through FastAPI's TestClient; the MCP tools are the in-process sample."""

import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from pydantic_ai.mcp import MCPToolset

from coliziune.api.app import Settings, create_app
from coliziune.api.members import add_member, deactivate
from coliziune.contracts import ModelEntry, ModelRegistry
from coliziune.db import apply_migrations, connect, database_url
from tests.api.test_queue import free_port
from tests.harness.sample_tools import server as sample_tools

pytestmark = pytest.mark.integration

ROOT = Path(__file__).parents[1]
ACT = "lege-1999-997"
TARGET = f"md/{ACT}/art-2/alin-1"
CHANGED = f"md/{ACT}/art-3/alin-1"
BILL_ID = UUID("7a1d5c9e-0000-4000-8000-000000000997")
BILL_CS = "bill-997-1999"
MEMBER_PREFIX = "test-api-"


def registry() -> ModelRegistry:
    down = f"http://127.0.0.1:{free_port()}/v1"
    entries = [
        ModelEntry(id=i, endpoint=down, model="m", tool_calling="native", context=8192, temperature=0)
        for i in ("demo", "other")
    ]
    return ModelRegistry(models=entries, hardware="test", default="demo")


def make_client(rate: int = 1000, tools: Any = None) -> TestClient:
    settings = Settings(
        database_url=database_url(), rate_per_minute=rate, cors_origins=["https://example.org"]
    )
    toolset = tools or (lambda: MCPToolset(sample_tools))
    return TestClient(create_app(settings, registry(), toolset=toolset))


@pytest.fixture
def conn() -> Iterator[Any]:
    with connect(autocommit=True) as conn:
        apply_migrations(conn)
        _cleanup(conn)
        conn.execute(
            "insert into act (id, kind, number, title) values (%s, 'law', '997', 'Legea de test')", (ACT,)
        )
        for pid, parent, ordinal in [
            (f"md/{ACT}/art-2", None, 2),
            (TARGET, f"md/{ACT}/art-2", 1),
            (f"md/{ACT}/art-3", None, 3),
            (CHANGED, f"md/{ACT}/art-3", 1),
        ]:
            conn.execute(
                "insert into provision (id, act_id, parent_id, ordinal) values (%s, %s, %s, %s)",
                (pid, ACT, parent, ordinal),
            )
        for pid, valid_from, text in [
            (TARGET, date(2000, 1, 1), "(1) Text inițial."),
            (CHANGED, date(2000, 1, 1), "(1) Text vechi."),
            (CHANGED, date(2026, 12, 20), "(1) Text mai nou decât proiectul."),
        ]:
            conn.execute(
                "insert into provision_version (provision_id, valid_from, text, content_hash)"
                " values (%s, %s, %s, 'test')",
                (pid, valid_from, text),
            )
        conn.execute(
            "insert into bill (id, registration_number, registered_on, title, status, authors, details,"
            " content_hash, updated_at) values (%s, 997, '1999-05-01', 'Proiect de test', 'în examinare',"
            " '[]', '{}', 'test', now())",
            (BILL_ID,),
        )
        body = json.loads(
            (ROOT / "fixtures" / "changesets" / "bill-363-2026.json").read_text(encoding="utf-8")
        )
        body.update(id=BILL_CS, origin={"kind": "bill", "bill_id": str(BILL_ID)})
        conn.execute(
            "insert into change_set (id, revision, bill_id, body, created_at) values (%s, 1, %s, %s, now())",
            (BILL_CS, BILL_ID, Jsonb(body)),
        )
        result = json.loads((ROOT / "fixtures" / "reviews" / "bare.json").read_text(encoding="utf-8"))
        conn.execute(
            "insert into review (id, change_set_id, revision, model, mode, priority, status, result,"
            " created_at, finished_at) values (%s, %s, 1, 'demo', 'bare', 10, 'done', %s, now(), now())",
            (result["review_id"], BILL_CS, Jsonb(result)),
        )
        yield conn
        _cleanup(conn)


def _cleanup(conn: Any) -> None:
    pattern = MEMBER_PREFIX + "%"
    mine = (
        "select id from change_set where body->'origin'->>'author' in"
        " (select id::text from member where name like %(pattern)s)"
    )
    params = {"pattern": pattern, "bill": BILL_CS}
    conn.execute(f"delete from review where change_set_id in ({mine}) or change_set_id = %(bill)s", params)
    conn.execute(f"delete from change_set where id in ({mine}) or id = %(bill)s", params)
    conn.execute("delete from bill where id = %s", (BILL_ID,))
    conn.execute("delete from provision_version where provision_id like %s", (f"md/{ACT}/%",))
    conn.execute("delete from provision where act_id = %s and parent_id is not null", (ACT,))
    conn.execute("delete from provision where act_id = %s", (ACT,))
    conn.execute("delete from act where id = %s", (ACT,))
    conn.execute("delete from member where name like %s", (pattern,))


@pytest.fixture
def client(conn) -> Iterator[TestClient]:
    with make_client() as client:
        yield client


def token(conn: Any, name: str = "ana") -> tuple[UUID, dict[str, str]]:
    member, secret = add_member(conn, MEMBER_PREFIX + name)
    return member.id, {"Authorization": f"Bearer {secret}"}


def draft(target: str = TARGET, text: str = "(1) Text propus.", base: str = "2026-12-19") -> dict[str, Any]:
    return {
        "title": "Propunere de test",
        "base_date": base,
        "edits": [{"action": "edit", "target": target, "text": text}],
    }


# ---- public reads ---------------------------------------------------------------------------------------


def test_bills_are_public_with_their_latest_review(client):
    listing = client.get("/api/v1/bills", params={"status": "în examinare"}).json()
    [bill] = [b for b in listing["items"] if b["id"] == str(BILL_ID)]
    assert bill["change_set"] == {"id": BILL_CS, "revision": 1, "status": "reviewable"}
    assert (bill["review"]["status"], bill["review"]["risk_score"]) == ("done", 14)
    detail = client.get(f"/api/v1/bills/{BILL_ID}").json()
    assert detail["change_set"]["id"] == BILL_CS and detail["documents"] == []
    assert client.get("/api/v1/bills/7a1d5c9e-0000-4000-8000-000000000000").status_code == 404


def test_change_sets_reviews_and_render_are_public(client):
    assert client.get(f"/api/v1/change-sets/{BILL_CS}").json()["id"] == BILL_CS
    assert client.get(f"/api/v1/change-sets/{BILL_CS}", params={"revision": 2}).status_code == 404
    rendered = client.get(f"/api/v1/change-sets/{BILL_CS}/render").json()
    assert rendered["revision"] == 1 and "Articolul" in rendered["text"]
    [summary] = client.get(f"/api/v1/change-sets/{BILL_CS}/reviews").json()
    review = client.get(f"/api/v1/reviews/{summary['review_id']}").json()
    assert review["status"] == "done" and review["result"]["risk_score"] == 14


def test_health_reports_each_dependency(client):
    assert client.get("/api/v1/health").json() == {
        "status": "degraded",
        "db": "ok",
        "model_endpoint": "unreachable",
    }


def test_provisions_and_search_go_through_the_mcp_tools(client):
    provision = client.get("/api/v1/provisions/md/cp/art-324/alin-1", params={"as_of": "2026-12-19"}).json()
    assert provision["version"] == "md/cp/art-324/alin-1@2009-04-14"
    assert client.get("/api/v1/provisions/md/cp/art-999").status_code == 404
    hits = client.get(
        "/api/v1/search", params={"q": "coruperea pasivă", "mode": "semantic", "limit": 2}
    ).json()
    assert len(hits) == 2
    assert (
        client.get("/api/v1/provisions/md/cp/art-324/alin-1/history").status_code == 503
    )  # not in the sample


def test_tool_server_down_is_503(conn):
    with make_client(tools=lambda: MCPToolset(f"http://127.0.0.1:{free_port()}/mcp")) as client:
        assert client.get("/api/v1/search", params={"q": "corupere"}).status_code == 503


def test_reads_are_rate_limited_per_client(conn):
    with make_client(rate=2) as client:
        assert [client.get(f"/api/v1/change-sets/{BILL_CS}").status_code for _ in range(3)] == [200, 200, 429]
        assert int(client.get("/api/v1/bills").headers["Retry-After"]) >= 1


def test_cors_lets_the_static_site_read(client):
    response = client.get("/api/v1/bills", headers={"Origin": "https://example.org"})
    assert response.headers["access-control-allow-origin"] == "https://example.org"


def test_cors_preflight_allows_the_token_and_the_ngrok_warning_header(client):
    response = client.options(
        "/api/v1/reviews",
        headers={
            "Origin": "https://example.org",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type,ngrok-skip-browser-warning",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://example.org"
    allowed = response.headers["access-control-allow-headers"].lower()
    assert all(h in allowed for h in ("authorization", "content-type", "ngrok-skip-browser-warning"))


def test_cors_preflight_refuses_other_origins(client):
    response = client.options(
        "/api/v1/bills",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert response.status_code == 400


# ---- member writes --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path, body",
    [
        ("/api/v1/proposals", draft()),
        ("/api/v1/proposals/manual-x/revisions", draft()),
        ("/api/v1/reviews", {}),
    ],
)
def test_writes_need_a_member_token(client, conn, path, body):
    assert client.post(path, json=body).status_code == 401
    assert client.post(path, json=body, headers={"Authorization": "Bearer wrong"}).status_code == 401
    member_id, headers = token(conn)
    deactivate(conn, member_id)
    assert client.post(path, json=body, headers=headers).status_code == 401


def test_a_proposal_is_stored_and_its_review_queued_first(client, conn):
    member_id, headers = token(conn)
    created = client.post("/api/v1/proposals", json=draft(), headers=headers, params={"model": "other"})
    assert created.status_code == 201
    body = created.json()
    assert body["revision"] == 1 and body["id"].startswith("manual-")
    change_set = client.get(f"/api/v1/change-sets/{body['id']}").json()
    assert change_set["origin"]["author"] == str(member_id)
    assert change_set["ops"][0]["op"] == "replace"
    review = conn.execute(
        "select priority, model, mode, status from review where id = %s", (body["review_id"],)
    )
    assert review.fetchone() == (0, "other", "harness", "queued")
    [listed] = client.get("/api/v1/proposals", params={"author": str(member_id)}).json()["items"]
    assert (listed["author"]["name"], listed["review"]["status"]) == (MEMBER_PREFIX + "ana", "queued")
    assert client.get(f"/api/v1/members/{member_id}").json()["name"] == MEMBER_PREFIX + "ana"


def test_only_the_author_submits_revisions(client, conn):
    _, author = token(conn, "ana")
    _, other = token(conn, "ion")
    proposal = client.post("/api/v1/proposals", json=draft(), headers=author).json()["id"]
    path = f"/api/v1/proposals/{proposal}/revisions"
    assert client.post(path, json=draft(text="(1) Alt text."), headers=other).status_code == 403
    revised = client.post(path, json=draft(text="(1) Alt text."), headers=author)
    assert revised.status_code == 201 and revised.json()["revision"] == 2
    reviews = client.get(f"/api/v1/change-sets/{proposal}/reviews").json()
    assert {(r["revision"], r["superseded"]) for r in reviews} == {(1, True), (2, False)}
    older = next(r["review_id"] for r in reviews if r["revision"] == 1)
    assert client.get(f"/api/v1/reviews/{older}").json()["superseded"] is True
    assert (
        client.post("/api/v1/proposals/manual-nope/revisions", json=draft(), headers=author).status_code
        == 404
    )


def test_stale_and_impossible_edits_are_refused(client, conn):
    _, headers = token(conn)
    stale = client.post("/api/v1/proposals", json=draft(target=CHANGED), headers=headers)
    assert stale.status_code == 409
    [rejection] = stale.json()["detail"]["rejections"]
    assert rejection["current_text"] == "(1) Text mai nou decât proiectul."
    missing = client.post("/api/v1/proposals", json=draft(target=f"md/{ACT}/art-9/alin-1"), headers=headers)
    assert missing.status_code == 422


def test_review_requests_are_checked(client, conn):
    _, headers = token(conn)
    request = {"change_set_id": BILL_CS, "model": "demo", "mode": "rag"}
    assert client.post("/api/v1/reviews", json=request, headers=headers).status_code == 202
    assert (
        client.post("/api/v1/reviews", json={**request, "model": "nope"}, headers=headers).status_code == 422
    )
    unknown = {**request, "change_set_id": "bill-1-1999"}
    assert client.post("/api/v1/reviews", json=unknown, headers=headers).status_code == 404


def test_a_review_request_needs_only_the_change_set(client, conn):
    _, headers = token(conn)
    response = client.post("/api/v1/reviews", json={"change_set_id": BILL_CS}, headers=headers)
    assert response.status_code == 202
    review = client.get(f"/api/v1/reviews/{response.json()['review_id']}").json()
    assert (review["model"], review["mode"], review["status"]) == ("demo", "harness", "queued")
