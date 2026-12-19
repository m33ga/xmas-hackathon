"""The HTTP API (docs/contracts.md section 9): public reads, member-only writes.

Every GET is open to anyone and rate limited per client. Every POST needs a member token
(`Authorization: Bearer <token>`) and answers 401 without a valid one.
"""

import math
import os
from collections.abc import Callable, Iterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date
from typing import Annotated, Any
from uuid import UUID

import httpx
import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg_pool import ConnectionPool
from pydantic import BaseModel
from pydantic_ai.mcp import MCPToolset

from coliziune import __version__
from coliziune.amendments.proposals import EditsRejected, StaleEdits
from coliziune.amendments.render import render
from coliziune.api import reads
from coliziune.api.members import Member, authenticate, get_member
from coliziune.api.proposals import NotTheAuthor, UnknownProposal, add_revision, create_proposal
from coliziune.api.queue import MANUAL_PRIORITY, UnknownChangeSet, enqueue, get_review
from coliziune.api.ratelimit import RateLimiter
from coliziune.contracts import ModelRegistry, ProposalDraft, ReviewRequest
from coliziune.contracts.review import Mode
from coliziune.db import database_url
from coliziune.harness import load_models
from coliziune.harness.retrieval import default_toolset
from coliziune.harness.session import ToolFailed, ToolSession

PREFIX = "/api/v1"
DEFAULT_RATE_PER_MINUTE = 120


class Settings(BaseModel):
    database_url: str
    rate_per_minute: int = DEFAULT_RATE_PER_MINUTE
    cors_origins: list[str] = ["*"]
    trust_forwarded: bool = False
    """Take the client address from X-Forwarded-For; set it only behind a proxy such as ngrok."""

    @classmethod
    def from_env(cls) -> "Settings":
        origins = os.environ.get("CORS_ORIGINS", "*")
        return cls(
            database_url=database_url(),
            rate_per_minute=int(os.environ.get("RATE_LIMIT_PER_MINUTE", DEFAULT_RATE_PER_MINUTE)),
            cors_origins=[o.strip() for o in origins.split(",") if o.strip()],
            trust_forwarded=os.environ.get("TRUST_FORWARDED", "") in {"1", "true", "yes"},
        )


def create_app(
    settings: Settings | None = None,
    registry: ModelRegistry | None = None,
    toolset: Callable[[], MCPToolset] = default_toolset,
) -> FastAPI:
    settings = settings or Settings.from_env()
    registry = registry or load_models()
    # Autocommit: each write endpoint wraps its work in one explicit transaction.
    pool = ConnectionPool(
        settings.database_url, min_size=1, max_size=8, open=False, kwargs={"autocommit": True}
    )
    limiter = RateLimiter(settings.rate_per_minute)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        pool.open()
        yield
        pool.close()

    app = FastAPI(
        title="Coliziune",
        version=__version__,
        lifespan=lifespan,
        docs_url=f"{PREFIX}/docs",
        openapi_url=f"{PREFIX}/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def rate_limit(request: Request, call_next):
        if request.method in {"GET", "HEAD"}:
            wait = limiter.take(_client(request, settings.trust_forwarded))
            if wait:
                return JSONResponse(
                    {"detail": "too many requests"},
                    status_code=429,
                    headers={"Retry-After": str(math.ceil(wait))},
                )
        return await call_next(request)

    def db() -> Iterator[psycopg.Connection]:
        with pool.connection() as conn:
            yield conn

    Db = Annotated[psycopg.Connection, Depends(db)]
    bearer = HTTPBearer(auto_error=False, description="Member token from `coliziune members add`")

    def member(
        conn: Db, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
    ) -> Member:
        token = credentials.credentials.strip() if credentials else ""
        found = authenticate(conn, token) if token else None
        if found is None:
            raise HTTPException(401, "a member token is needed", headers={"WWW-Authenticate": "Bearer"})
        return found

    CurrentMember = Annotated[Member, Depends(member)]

    def model_and_mode(model: str | None, mode: str) -> tuple[str, Mode]:
        if mode not in ("bare", "rag", "harness"):
            raise HTTPException(422, f"unknown mode {mode!r}")
        if model is None:
            return registry.default_entry.id, mode  # type: ignore[return-value]
        try:
            return registry.get(model).id, mode  # type: ignore[return-value]
        except KeyError:
            raise HTTPException(422, f"no model {model!r} in the registry") from None

    # ---- public reads -------------------------------------------------------------------------------

    @app.get(f"{PREFIX}/health", tags=["health"])
    def health(conn: Db) -> dict[str, Any]:
        db_ok = conn.execute("select 1").fetchone() is not None
        try:
            endpoint = registry.default_entry.endpoint.rstrip("/")
            model_ok = httpx.get(f"{endpoint}/models", timeout=2).status_code == 200
        except httpx.HTTPError:
            model_ok = False
        return {
            "status": "ok" if db_ok and model_ok else "degraded",
            "db": "ok" if db_ok else "down",
            "model_endpoint": "ok" if model_ok else "unreachable",
        }

    @app.get(f"{PREFIX}/bills", tags=["bills"])
    def bills(conn: Db, status: str | None = None, page: Annotated[int, Query(ge=1)] = 1) -> dict[str, Any]:
        return reads.list_bills(conn, status, page)

    @app.get(f"{PREFIX}/bills/{{bill_id}}", tags=["bills"])
    def bill(bill_id: UUID, conn: Db) -> dict[str, Any]:
        return _found(reads.get_bill(conn, bill_id), f"no bill {bill_id}")

    @app.get(f"{PREFIX}/change-sets/{{change_set_id}}", tags=["change sets"])
    def change_set(change_set_id: str, conn: Db, revision: Annotated[int | None, Query(ge=1)] = None) -> Any:
        found = _found(reads.get_change_set(conn, change_set_id, revision), f"no change set {change_set_id}")
        return found.model_dump(mode="json")

    @app.get(f"{PREFIX}/change-sets/{{change_set_id}}/render", tags=["change sets"])
    def change_set_render(
        change_set_id: str, conn: Db, revision: Annotated[int | None, Query(ge=1)] = None
    ) -> dict[str, Any]:
        found = _found(reads.get_change_set(conn, change_set_id, revision), f"no change set {change_set_id}")
        return {"id": found.id, "revision": found.revision, "text": render(found)}

    @app.get(f"{PREFIX}/change-sets/{{change_set_id}}/reviews", tags=["change sets"])
    def change_set_reviews(change_set_id: str, conn: Db) -> list[dict[str, Any]]:
        return reads.change_set_reviews(conn, change_set_id)

    @app.get(f"{PREFIX}/reviews/{{review_id}}", tags=["reviews"])
    def review(review_id: UUID, conn: Db) -> dict[str, Any]:
        row = _found(get_review(conn, review_id), f"no review {review_id}")
        return {
            "review_id": row.id,
            "change_set_id": row.change_set_id,
            "revision": row.revision,
            "model": row.model,
            "mode": row.mode,
            "status": row.status,
            "created_at": row.created_at,
            "finished_at": row.finished_at,
            "error": row.error,
            "result": row.result.model_dump(mode="json") if row.result else None,
        }

    @app.get(f"{PREFIX}/proposals", tags=["proposals"])
    def proposals(
        conn: Db, author: UUID | None = None, page: Annotated[int, Query(ge=1)] = 1
    ) -> dict[str, Any]:
        return reads.list_proposals(conn, author, page)

    @app.get(f"{PREFIX}/members/{{member_id}}", tags=["members"])
    def member_profile(member_id: UUID, conn: Db) -> dict[str, Any]:
        found = _found(get_member(conn, member_id), f"no member {member_id}")
        return {"id": found.id, "name": found.name, "role": found.role}

    async def call_tool(name: str, args: dict[str, Any], as_of: date | None) -> Any:
        session = ToolSession(toolset(), as_of=(as_of or date.today()).isoformat(), budget=0)
        try:
            await session.toolset.__aenter__()
        except (RuntimeError, OSError) as error:
            raise HTTPException(503, f"the tool server is not reachable ({error})") from error
        try:
            await session.load_tools()
            if not session.has(name):
                raise HTTPException(503, f"the tool server has no {name} tool yet")
            return await session.call(name, args)
        except ToolFailed as error:
            raise HTTPException(404, str(error)) from error
        finally:
            await session.toolset.__aexit__(None, None, None)

    @app.get(f"{PREFIX}/provisions/{{provision_id:path}}/history", tags=["law"])
    async def provision_history(provision_id: str) -> Any:
        return await call_tool("get_history", {"id": provision_id}, None)

    @app.get(f"{PREFIX}/provisions/{{provision_id:path}}", tags=["law"])
    async def provision(provision_id: str, as_of: date | None = None) -> Any:
        return await call_tool("get_provision", {"id": provision_id}, as_of)

    @app.get(f"{PREFIX}/search", tags=["law"])
    async def search(
        q: Annotated[str, Query(min_length=2, max_length=500)],
        mode: Annotated[str, Query(pattern="^(text|semantic)$")] = "text",
        as_of: date | None = None,
        limit: Annotated[int, Query(ge=1, le=50)] = 10,
    ) -> Any:
        return await call_tool(f"search_{mode}", {"query": q, "limit": limit}, as_of)

    # ---- member writes ------------------------------------------------------------------------------

    @app.post(f"{PREFIX}/proposals", status_code=201, tags=["proposals"])
    def propose(
        draft: ProposalDraft, who: CurrentMember, conn: Db, model: str | None = None, mode: str = "harness"
    ) -> dict[str, Any]:
        model_id, review_mode = model_and_mode(model, mode)
        with conn.transaction():
            change_set = _drafted(lambda: create_proposal(conn, who.id, draft))
            review_id = enqueue(conn, change_set.id, change_set.revision, model_id, review_mode)
        return {"id": change_set.id, "revision": change_set.revision, "review_id": review_id}

    @app.post(f"{PREFIX}/proposals/{{proposal_id}}/revisions", status_code=201, tags=["proposals"])
    def revise(
        proposal_id: str,
        draft: ProposalDraft,
        who: CurrentMember,
        conn: Db,
        model: str | None = None,
        mode: str = "harness",
    ) -> dict[str, Any]:
        model_id, review_mode = model_and_mode(model, mode)
        with conn.transaction():
            try:
                change_set = _drafted(lambda: add_revision(conn, proposal_id, who.id, draft))
            except UnknownProposal as error:
                raise HTTPException(404, str(error)) from error
            except NotTheAuthor as error:
                raise HTTPException(403, str(error)) from error
            review_id = enqueue(conn, change_set.id, change_set.revision, model_id, review_mode)
        return {"id": change_set.id, "revision": change_set.revision, "review_id": review_id}

    @app.post(f"{PREFIX}/reviews", status_code=202, tags=["reviews"])
    def request_review(request: ReviewRequest, who: CurrentMember, conn: Db) -> dict[str, Any]:
        model_id, review_mode = model_and_mode(request.model, request.mode)
        with conn.transaction():
            try:
                review_id = enqueue(
                    conn,
                    request.change_set_id,
                    request.revision,
                    model_id,
                    review_mode,
                    priority=MANUAL_PRIORITY,
                    tool_budget=request.tool_budget,
                )
            except UnknownChangeSet as error:
                raise HTTPException(404, str(error)) from error
        return {"review_id": review_id}

    return app


def _client(request: Request, trust_forwarded: bool) -> str:
    if trust_forwarded and (forwarded := request.headers.get("X-Forwarded-For")):
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _found(value: Any, message: str) -> Any:
    if value is None:
        raise HTTPException(404, message)
    return value


def _drafted(build: Callable[[], Any]) -> Any:
    """Run a proposal build; rejected edits become 409 (stale, with the current text) or 422."""
    try:
        return build()
    except StaleEdits as error:
        raise HTTPException(
            409,
            {
                "message": "edits target text changed after the base date",
                "rejections": [asdict(r) for r in error.rejections],
            },
        ) from error
    except EditsRejected as error:
        raise HTTPException(
            422,
            {"message": "some edits cannot be applied", "rejections": [asdict(r) for r in error.rejections]},
        ) from error
