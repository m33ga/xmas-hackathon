"""The `coliziune` command line. Each area adds its own command group here (docs/contracts.md section 11)."""

import logging
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, cast, get_args

import typer

from coliziune import __version__
from coliziune.contracts.registry import ModelRegistry
from coliziune.contracts.review import Mode
from coliziune.db import apply_migrations, connect

if TYPE_CHECKING:
    from mcp.server.mcpserver import MCPServer

MODES: tuple[str, ...] = get_args(Mode)

app = typer.Typer(help="OpenLex: review of Moldovan draft laws.", no_args_is_help=True)
db_app = typer.Typer(help="Database commands.", no_args_is_help=True)
app.add_typer(db_app, name="db")


@app.callback()
def main() -> None:
    level = os.environ.get("LOG_LEVEL", "INFO")
    logging.basicConfig(level=level, format="%(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "httpx2", "httpcore", "openai", "mcp", "fastmcp"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    if sys.platform == "win32":
        # `ops up` stops its services with CTRL_BREAK_EVENT (Windows cannot send Ctrl+C to one process):
        # treat it as Ctrl+C, so `finally` blocks run (the tunnel stops ngrok, the worker requeues).
        import signal

        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    # Romanian text must print on Windows consoles that default to a legacy code page.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


@app.command()
def version() -> None:
    """Print the version."""
    typer.echo(__version__)


@db_app.command("migrate")
def db_migrate() -> None:
    """Apply pending migrations from db/migrations."""
    with connect() as conn:
        applied = apply_migrations(conn)
    typer.echo(f"applied {len(applied)} migration(s)" + (": " + ", ".join(applied) if applied else ""))


reviews_app = typer.Typer(help="Reviews of change sets.", no_args_is_help=True)
app.add_typer(reviews_app, name="reviews")
models_app = typer.Typer(help="Models and the model registry.", no_args_is_help=True)
app.add_typer(models_app, name="models")


@reviews_app.command("run")
def reviews_run(
    change_set: Annotated[Path, typer.Option(help="Change set JSON file (contract 4)", exists=True)],
    model: Annotated[str, typer.Option(help="Model id from the model registry")],
    mode: Annotated[str, typer.Option(help="bare, rag or harness")] = "bare",
    out: Annotated[Path | None, typer.Option(help="Write the review result JSON here")] = None,
    tool_budget: Annotated[
        int, typer.Option(min=0, help="Tool calls the model may make in harness mode")
    ] = 8,
) -> None:
    """Review one change set file with one model and print the result (contract 7)."""
    from coliziune.contracts import ChangeSet
    from coliziune.harness import load_models, run_review
    from coliziune.harness.review import NotReviewable, ReviewFailed, ServiceUnavailable

    if mode not in MODES:
        raise typer.BadParameter(f"mode must be one of {', '.join(MODES)}", param_hint="--mode")
    registry = load_models()
    parsed = ChangeSet.model_validate_json(change_set.read_text(encoding="utf-8"))
    try:
        entry = registry.get(model)
    except KeyError:
        raise typer.BadParameter(f"no model {model!r} in the registry", param_hint="--model") from None
    try:
        result = run_review(
            parsed, entry, cast(Mode, mode), hardware=registry.hardware, tool_budget=tool_budget
        )
    except (NotImplementedError, NotReviewable, ServiceUnavailable, ReviewFailed) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None
    payload = result.model_dump_json(indent=2)
    if out is not None:
        out.write_text(payload + "\n", encoding="utf-8")
    typer.echo(payload)


@reviews_app.command("queue")
def reviews_queue(
    change_set_id: Annotated[str, typer.Argument(help="Id of a stored change set")],
    revision: Annotated[int | None, typer.Option(help="Revision to review (default: the latest)")] = None,
    model: Annotated[str | None, typer.Option(help="Model id (default: the registry's default)")] = None,
    mode: Annotated[str, typer.Option(help="bare, rag or harness")] = "harness",
    priority: Annotated[int, typer.Option(help="0 runs first (manual proposals), 10 for bills")] = 0,
    tool_budget: Annotated[
        int, typer.Option(min=0, help="Tool calls the model may make in harness mode")
    ] = 8,
) -> None:
    """Queue a review of a stored change set revision and print its id."""
    from coliziune.api.queue import UnknownChangeSet, enqueue
    from coliziune.harness import load_models

    if mode not in MODES:
        raise typer.BadParameter(f"mode must be one of {', '.join(MODES)}", param_hint="--mode")
    model_id = _model_id(load_models(), model)
    with connect() as conn:
        try:
            review_id = enqueue(
                conn,
                change_set_id,
                revision,
                model_id,
                cast(Mode, mode),
                priority=priority,
                tool_budget=tool_budget,
            )
        except UnknownChangeSet as error:
            typer.echo(f"error: {error}", err=True)
            raise typer.Exit(1) from None
        conn.commit()
    typer.echo(str(review_id))


@reviews_app.command("queue-bills")
def reviews_queue_bills(
    model: Annotated[str | None, typer.Option(help="Model id (default: the registry's default)")] = None,
    mode: Annotated[str, typer.Option(help="bare, rag or harness")] = "harness",
) -> None:
    """Queue a review for every reviewable bill revision that has none yet."""
    from coliziune.api.queue import enqueue_unreviewed_bills
    from coliziune.harness import load_models

    if mode not in MODES:
        raise typer.BadParameter(f"mode must be one of {', '.join(MODES)}", param_hint="--mode")
    model_id = _model_id(load_models(), model)
    with connect() as conn:
        queued = enqueue_unreviewed_bills(conn, model_id, cast(Mode, mode))
        conn.commit()
    typer.echo(f"queued {queued} bill review(s)")


@reviews_app.command("run-queue")
def reviews_run_queue(
    max_priority: Annotated[
        int | None, typer.Option(help="Only run reviews up to this priority, e.g. 0 by day for manual ones")
    ] = None,
    limit: Annotated[int | None, typer.Option(help="Stop after this many reviews")] = None,
    watch: Annotated[
        float | None, typer.Option(help="Keep running; look for new reviews every this many seconds")
    ] = None,
) -> None:
    """Run queued reviews, most urgent first; each pass is logged as a review-queue pipeline_run."""
    import time

    from coliziune.api.queue import has_queued, work
    from coliziune.harness import load_models
    from coliziune.harness.errors import ServiceUnavailable

    registry = load_models()
    with connect(autocommit=True) as conn:
        while True:
            if has_queued(conn, max_priority):
                try:
                    stats = work(conn, registry, max_priority=max_priority, limit=limit)
                except ServiceUnavailable as error:
                    typer.echo(f"error: {error}", err=True)
                    if watch is None:
                        raise typer.Exit(1) from None
                else:
                    typer.echo(", ".join(f"{key} {value}" for key, value in stats.items()))
            elif watch is None:
                typer.echo("no queued reviews")
            if watch is None:
                return
            time.sleep(watch)


def _model_id(registry: ModelRegistry, model: str | None) -> str:
    if model is None:
        return registry.default_entry.id
    try:
        return registry.get(model).id
    except KeyError:
        raise typer.BadParameter(f"no model {model!r} in the registry", param_hint="--model") from None


@models_app.command("list")
def models_list() -> None:
    """List the models in the registry."""
    from coliziune.harness import load_models

    registry = load_models()
    for entry in registry.models:
        default = "\tdefault" if entry.id == registry.default_entry.id else ""
        typer.echo(f"{entry.id}\t{entry.tool_calling}\t{entry.endpoint}\t{entry.model}{default}")


@models_app.command("check")
def models_check(
    model: Annotated[str | None, typer.Option(help="Model id (default: the registry's default)")] = None,
) -> None:
    """Check that a model's server answers and has the model loaded. Exits 1 if not."""
    from coliziune.harness import load_models
    from coliziune.harness.errors import ModelUnavailable
    from coliziune.harness.registry import served_models

    registry = load_models()
    entry = registry.get(_model_id(registry, model))
    try:
        served = served_models(entry)
    except ModelUnavailable as error:
        typer.echo(f"error: {error}. Is the model server running?", err=True)
        raise typer.Exit(1) from None
    if entry.model not in served:
        listed = ", ".join(served) or "none"
        typer.echo(
            f"error: {entry.endpoint} does not serve {entry.model!r} (model {entry.id!r}); "
            f"it serves: {listed}. Load the model, e.g. `lms load <name>`, or fix `model` in the registry.",
            err=True,
        )
        raise typer.Exit(1)
    typer.echo(f"ok: {entry.id} -> {entry.model} at {entry.endpoint}")


@models_app.command("fake")
def models_fake(
    port: Annotated[int, typer.Option(help="Port to listen on")] = 1235,
    script: Annotated[Path | None, typer.Option(help="JSON answer to return for every request")] = None,
) -> None:
    """Serve a scripted OpenAI-compatible model for tests and demos without a GPU."""
    from coliziune.harness.fake_model import serve

    server = serve(port=port, script=script)
    typer.echo(f"fake model on http://127.0.0.1:{port}/v1")
    server.serve_forever()


bills_app = typer.Typer(help="Bills from the Parliament portal.", no_args_is_help=True)
app.add_typer(bills_app, name="bills")


@bills_app.command("sync")
def bills_sync(
    full: Annotated[bool, typer.Option("--full", help="Fetch the details of every bill again")] = False,
    limit: Annotated[int | None, typer.Option(help="Stop after this many bills of the list")] = None,
    delay: Annotated[float, typer.Option(help="Seconds between requests to the portal")] = 1.0,
    recheck_hours: Annotated[float, typer.Option(help="Check bills in progress again after this long")] = 24,
    raw_dir: Annotated[
        Path | None, typer.Option(help="Raw store folder (default RAW_DIR or data/raw)")
    ] = None,
    rebuild_change_sets: Annotated[
        bool,
        typer.Option("--rebuild-change-sets", help="Also rebuild the change set of every bill with text"),
    ] = False,
) -> None:
    """Store every bill on the portal with its documents, text and change set; logs a pipeline_run."""
    import json
    from datetime import timedelta

    from coliziune.bills import sync
    from coliziune.db import record_run
    from coliziune.sources.parlament import PortalClient
    from coliziune.sources.raw import RawStore, raw_root

    store = RawStore(raw_dir or raw_root())
    with (
        connect(autocommit=True) as conn,
        record_run(conn, sync.JOB) as run,
        PortalClient(delay=delay) as portal,
    ):
        stats = sync.sync_bills(
            conn, portal, store, recheck=timedelta(hours=recheck_hours), full=full, limit=limit
        )
        run.stats = stats.as_dict()
        if rebuild_change_sets:
            rebuilt = sync.rebuild_change_sets(conn)
            run.stats["rebuild"] = rebuilt.as_dict()
            stats.failed.extend(rebuilt.failed)
        if stats.failed:
            run.error = f"{len(stats.failed)} bill(s) failed"
    typer.echo(json.dumps(run.stats, ensure_ascii=False, indent=2))
    if stats.failed:
        raise typer.Exit(1)


gazette_app = typer.Typer(help="Issues of the Monitorul Oficial.", no_args_is_help=True)
app.add_typer(gazette_app, name="gazette")


@gazette_app.command("sync")
def gazette_sync(
    since: Annotated[
        str | None,
        typer.Option(help="First publication date, YYYY-MM-DD (default: 2 weeks before the newest)"),
    ] = None,
    until: Annotated[
        str | None, typer.Option(help="Last publication date, YYYY-MM-DD (default: today)")
    ] = None,
    limit: Annotated[int | None, typer.Option(help="Stop after this many listed issues")] = None,
    delay: Annotated[float, typer.Option(help="Seconds between requests to monitorul.gov.md")] = 1.0,
    refetch: Annotated[bool, typer.Option("--refetch", help="Download PDFs again even when stored")] = False,
    laws_only: Annotated[
        bool, typer.Option("--laws-only", help="Download only issues that hold a law in Part I")
    ] = False,
    raw_dir: Annotated[
        Path | None, typer.Option(help="Raw store folder (default RAW_DIR or data/raw)")
    ] = None,
) -> None:
    """Store Monitorul Oficial issues and their PDFs (Part I when split); logs a pipeline_run."""
    import json
    from datetime import date

    from coliziune.db import record_run
    from coliziune.sources.monitorul import MonitorulClient
    from coliziune.sources.monitorul import sync as gazette
    from coliziune.sources.raw import RawStore, raw_root

    def parse_day(value: str, name: str) -> date:
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise typer.BadParameter("expected YYYY-MM-DD", param_hint=name) from None

    store = RawStore(raw_dir or raw_root())
    with (
        connect(autocommit=True) as conn,
        record_run(conn, gazette.JOB) as run,
        MonitorulClient(delay=delay) as client,
    ):
        first = parse_day(since, "--since") if since else gazette.default_since(conn)
        last = parse_day(until, "--until") if until else date.today()
        stats = gazette.sync_gazette(
            conn, client, store, since=first, until=last, limit=limit, refetch=refetch, laws_only=laws_only
        )
        run.stats = stats.as_dict()
        from coliziune.sources.monitorul.bill_links import link_bills

        run.stats["bill_links"] = link_bills(conn).as_dict()
        if stats.failed:
            run.error = f"{len(stats.failed)} issue(s) failed"
    typer.echo(json.dumps(run.stats, ensure_ascii=False, indent=2))
    if stats.failed:
        raise typer.Exit(1)


members_app = typer.Typer(help="Member accounts: only members propose changes.", no_args_is_help=True)
app.add_typer(members_app, name="members")


@members_app.command("add")
def members_add(
    name: Annotated[str, typer.Option(help="Name shown with the member's proposals")],
    role: Annotated[str, typer.Option(help="member or admin")] = "member",
) -> None:
    """Add a member and print their token. It is shown only this once."""
    from coliziune.api.members import add_member

    if role not in ("member", "admin"):
        raise typer.BadParameter("role must be member or admin", param_hint="--role")
    with connect() as conn:
        member, token = add_member(conn, name, role)  # type: ignore[arg-type]
        conn.commit()
    typer.echo(f"member {member.id} ({member.name}, {member.role})")
    typer.echo(f"token: {token}")
    typer.echo("Give the token to the member now; it is not stored and cannot be shown again.", err=True)


@members_app.command("list")
def members_list() -> None:
    """List members (never their tokens)."""
    from coliziune.api.members import list_members

    with connect() as conn:
        for member in list_members(conn):
            state = "active" if member.active else "deactivated"
            typer.echo(f"{member.id}\t{member.name}\t{member.role}\t{state}")


@members_app.command("deactivate")
def members_deactivate(member_id: Annotated[str, typer.Argument(help="Member id")]) -> None:
    """Revoke a member's token. Their proposals stay."""
    from uuid import UUID

    from coliziune.api.members import deactivate

    with connect() as conn:
        found = deactivate(conn, UUID(member_id))
        conn.commit()
    if not found:
        typer.echo(f"error: no member {member_id}", err=True)
        raise typer.Exit(1)
    typer.echo(f"deactivated {member_id}")


api_app = typer.Typer(help="The HTTP API.", no_args_is_help=True)
app.add_typer(api_app, name="api")


@api_app.command("serve")
def api_serve(
    host: Annotated[str, typer.Option(help="Address to listen on")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port to listen on")] = 8000,
) -> None:
    """Serve the API under /api/v1 (docs at /api/v1/docs)."""
    import uvicorn

    from coliziune.api.app import create_app

    uvicorn.run(create_app(), host=host, port=port, proxy_headers=False)


ops_app = typer.Typer(help="The daily pipeline, its run log and the static export.", no_args_is_help=True)
app.add_typer(ops_app, name="ops")


@ops_app.command("daily")
def ops_daily(
    schedule: Annotated[Path, typer.Option(help="Pipeline steps", exists=True)] = Path(
        "config/schedule.yaml"
    ),
) -> None:
    """Run the daily pipeline once; exits 1 if a step failed."""
    import json

    from coliziune.ops.daily import load_schedule, run_daily

    with connect(autocommit=True) as conn:
        results = run_daily(conn, load_schedule(schedule))
    typer.echo(json.dumps(results, ensure_ascii=False, indent=2))
    if any(r["outcome"] == "failed" for r in results.values()):
        raise typer.Exit(1)


@ops_app.command("schedule")
def ops_schedule(
    at: Annotated[str, typer.Option(help="Local time to run the daily pipeline, HH:MM")] = "02:00",
    schedule: Annotated[Path, typer.Option(help="Pipeline steps", exists=True)] = Path(
        "config/schedule.yaml"
    ),
) -> None:
    """Stay running and run the daily pipeline every day at a fixed time."""
    from datetime import datetime

    from coliziune.ops.daily import load_schedule, next_run, run_daily, sleep_until

    while True:
        moment = next_run(at, datetime.now())
        typer.echo(f"next daily run at {moment:%Y-%m-%d %H:%M}")
        sleep_until(moment)
        with connect(autocommit=True) as conn:
            results = run_daily(conn, load_schedule(schedule))
        typer.echo(", ".join(f"{name} {r['outcome']}" for name, r in results.items()))


@ops_app.command("runs")
def ops_runs(
    job: Annotated[str | None, typer.Option(help="Only this job, e.g. daily or review-queue")] = None,
    limit: Annotated[int, typer.Option(help="How many runs")] = 20,
) -> None:
    """Show the pipeline run log, newest first."""
    from coliziune.api.reads import list_runs

    with connect() as conn:
        for run in list_runs(conn, job, limit):
            took = (
                f"{(run['finished_at'] - run['started_at']).total_seconds():.0f}s"
                if run["finished_at"]
                else "running"
            )
            state = f"error: {run['error']}" if run["error"] else "ok"
            typer.echo(f"{run['id']}\t{run['started_at']:%Y-%m-%d %H:%M}\t{run['job']}\t{took}\t{state}")


@ops_app.command("export")
def ops_export(
    out: Annotated[Path, typer.Option(help="Folder to write")] = Path("data/export"),
) -> None:
    """Write public bills, proposals and reviews as static JSON laid out like the API; logs a pipeline_run."""
    from coliziune.db import record_run
    from coliziune.ops.export import export

    with connect(autocommit=True) as conn, record_run(conn, "export") as run:
        run.stats = export(conn, out)
    typer.echo(", ".join(f"{key} {value}" for key, value in run.stats.items()))


@ops_app.command("tunnel")
def ops_tunnel(
    port: Annotated[int, typer.Option(help="Local port of `coliziune api serve`")] = 8000,
    domain: Annotated[
        str | None, typer.Option(help="Static ngrok domain, e.g. name.ngrok-free.app (default: NGROK_DOMAIN)")
    ] = None,
) -> None:
    """Expose the API through ngrok for the demo, check /health through it, and stay up until Ctrl+C."""
    from dotenv import load_dotenv

    from coliziune.ops.tunnel import TunnelError, check_health, start

    load_dotenv()
    try:
        tunnel = start(port, domain or os.environ.get("NGROK_DOMAIN") or None)
    except TunnelError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None
    try:
        typer.echo(f"public URL: {tunnel.url}")
        typer.echo(
            f"API base:   {tunnel.url}/api/v1 (browsers must send the ngrok-skip-browser-warning header)"
        )
        status, body = check_health(tunnel.url or "", attempts=5)
        typer.echo(f"health through the tunnel: {status or 'no answer'} {body}")
        typer.echo("tunnel up; press Ctrl+C to stop")
        code = tunnel.wait()
        typer.echo(f"error: ngrok exited with code {code}:\n{tunnel.last_lines()}", err=True)
        raise typer.Exit(1)
    except KeyboardInterrupt:
        typer.echo("stopping ngrok")
    finally:
        tunnel.stop()


corpus_app = typer.Typer(help="The corpus: versioned provisions of the codes.", no_args_is_help=True)
app.add_typer(corpus_app, name="corpus")


@corpus_app.command("rebuild")
def corpus_rebuild(
    act: Annotated[str, typer.Option(help="Act code, e.g. cp")] = "cp",
    raw_dir: Annotated[
        Path | None, typer.Option(help="Raw store folder (default RAW_DIR or data/raw)")
    ] = None,
    base_only: Annotated[
        bool, typer.Option("--base-only", help="Only the base text, without replaying amending laws")
    ] = False,
) -> None:
    """Rebuild an act: its republication, then every amending law since; logs a pipeline_run."""
    import json

    from coliziune.corpus import rebuild as corpus
    from coliziune.db import record_run
    from coliziune.sources.raw import RawStore, raw_root

    store = RawStore(raw_dir or raw_root())
    with connect(autocommit=True) as conn, record_run(conn, corpus.JOB) as run:
        try:
            stats = corpus.rebuild(conn, store, act, base_only=base_only)
        except (corpus.MissingSource, ValueError) as error:
            run.error = str(error)
            typer.echo(f"error: {error}", err=True)
            raise typer.Exit(1) from None
        run.stats = stats.as_dict()
        if stats.problems:
            run.error = f"{len(stats.problems)} parse problem(s)"
    typer.echo(json.dumps(run.stats, ensure_ascii=False, indent=2))
    if stats.problems:
        raise typer.Exit(1)


tools_app = typer.Typer(help="MCP tools over the corpus (contract 5).", no_args_is_help=True)
app.add_typer(tools_app, name="tools")


@tools_app.command("serve")
def tools_serve(
    http: Annotated[
        int | None, typer.Option(help="Serve streamable HTTP on this port (path /mcp); stdio when omitted")
    ] = None,
    fake: Annotated[
        bool, typer.Option("--fake", help="Serve a corpus SQL fixture from memory, without Postgres")
    ] = False,
    corpus: Annotated[
        Path | None,
        typer.Option(help="Corpus SQL fixture for --fake (default: tests/fixtures/corpus/cp-sample.sql)"),
    ] = None,
    benchmark: Annotated[
        Path | None, typer.Option(exists=True, help="Isolated benchmark change-set overlay (JSONL)")
    ] = None,
) -> None:
    """Serve the MCP tools over stdio, or over streamable HTTP with --http.

    Without --fake the tools read the corpus in Postgres (DATABASE_URL), and search_semantic embeds queries
    with the model at EMBEDDINGS_URL.
    """
    server = _fake_tool_server(corpus, benchmark) if fake else _postgres_tool_server(benchmark)
    if http is None:
        server.run("stdio")  # stdout carries the protocol: print nothing else there
        return
    typer.echo(f"tools on http://127.0.0.1:{http}/mcp", err=True)
    server.run("streamable-http", host="127.0.0.1", port=http)


def _fake_tool_server(corpus: Path | None, benchmark: Path | None = None) -> "MCPServer":
    from coliziune.tools.server import fake_server
    from coliziune.tools.store import FIXTURE_CORPUS_PATH

    path = corpus or FIXTURE_CORPUS_PATH
    if not path.is_file():
        typer.echo(f"error: no corpus fixture at {path}", err=True)
        raise typer.Exit(1)
    return fake_server(path, benchmark=benchmark)


def _postgres_tool_server(benchmark: Path | None = None) -> "MCPServer":
    import psycopg

    from coliziune.embeddings import HttpEmbedder
    from coliziune.tools.server import postgres_server

    try:
        conn = connect(autocommit=True)
    except psycopg.OperationalError as error:
        typer.echo(
            f"error: cannot reach Postgres ({error}); start it with `docker compose up -d --wait`", err=True
        )
        raise typer.Exit(1) from None
    provisions, chunks = conn.execute(
        "select (select count(*) from provision), (select count(*) from chunk)"
    ).fetchone()
    typer.echo(f"corpus: {provisions} provisions, {chunks} chunks", err=True)
    if not chunks:
        typer.echo("warning: no chunks, so searches find nothing; run `coliziune corpus index`", err=True)
    embedder = HttpEmbedder()
    typer.echo(f"search_semantic embeds queries with {embedder.model} at {embedder.url}", err=True)
    return postgres_server(conn, embedder, benchmark=benchmark)


@corpus_app.command("index")
def corpus_index(
    changed_only: Annotated[
        bool, typer.Option("--changed-only", help="Only versions that have no chunk yet")
    ] = False,
    act: Annotated[str | None, typer.Option(help="Only this act, e.g. cp")] = None,
) -> None:
    """Chunks, full-text vectors and bge-m3 embeddings of the corpus; logs a pipeline_run."""
    import json

    from coliziune.corpus import index as corpus_index_module
    from coliziune.db import record_run
    from coliziune.embeddings import EmbeddingError, HttpEmbedder

    with (
        connect(autocommit=True) as conn,
        record_run(conn, corpus_index_module.JOB) as run,
        HttpEmbedder() as embedder,
    ):
        try:
            stats = corpus_index_module.index_corpus(conn, embedder, act=act, changed_only=changed_only)
        except EmbeddingError as error:
            run.error = str(error)
            typer.echo(f"error: {error}", err=True)
            raise typer.Exit(1) from None
        run.stats = stats.as_dict()
    typer.echo(json.dumps(run.stats, ensure_ascii=False, indent=2))


@corpus_app.command("verify")
def corpus_verify(
    snapshots: Annotated[
        Path,
        typer.Option(help="Clone of lexifina/moldova-law holding the archived register texts", exists=True),
    ] = Path("data/snapshots/moldova-law"),
    act: Annotated[str, typer.Option(help="Act code")] = "cp",
    out: Annotated[Path, typer.Option(help="Write the report here")] = Path("docs/corpus-match-rate.md"),
) -> None:
    """Compare the corpus with independent consolidated snapshots and write the match rate."""
    from coliziune.corpus.verify import report, verify

    with connect() as conn:
        title = conn.execute("select title from act where id = %s", (act,)).fetchone()
        results = verify(conn, act, snapshots)
    out.write_text(report(results, title[0] if title else act), encoding="utf-8")
    for r in results:
        typer.echo(
            f"{r.in_force.isoformat()}  {r.identical}/{r.compared}  {r.rate:.1%}  missing {len(r.missing)}"
        )
    typer.echo(f"wrote {out}")


@corpus_app.command("import-snapshot")
def corpus_import_snapshot(
    act: Annotated[str, typer.Option(help="Act code, e.g. cp")] = "cp",
    file: Annotated[
        Path | None,
        typer.Option(help="Snapshot text, with its .json next to it (default: the committed snapshot)"),
    ] = None,
    raw_dir: Annotated[
        Path | None, typer.Option(help="Raw store folder (default RAW_DIR or data/raw)")
    ] = None,
    replay: Annotated[
        bool,
        typer.Option("--replay", help="Then replay the amending laws in force after the snapshot's day"),
    ] = False,
) -> None:
    """Backup corpus: add the State Register's consolidated text of an act; logs a pipeline_run.

    A fallback for when the gazette pipeline is unavailable or incomplete, not the source of truth.
    """
    import json

    from coliziune.corpus import snapshot
    from coliziune.corpus.store import NewerVersions
    from coliziune.db import record_run
    from coliziune.sources.raw import RawStore, raw_root

    store = RawStore(raw_dir or raw_root())
    with connect(autocommit=True) as conn, record_run(conn, snapshot.JOB) as run:
        try:
            stats = snapshot.import_snapshot(conn, store, act, file, replay=replay)
        except (snapshot.MissingSnapshot, NewerVersions, ValueError) as error:
            run.error = str(error)
            typer.echo(f"error: {error}", err=True)
            raise typer.Exit(1) from None
        run.stats = stats.as_dict()
    typer.echo(json.dumps(run.stats, ensure_ascii=False, indent=2))


bench_app = typer.Typer(
    help="Benchmark: golden set, runs and report (docs/evaluation.md).", no_args_is_help=True
)
app.add_typer(bench_app, name="bench")


@bench_app.command("export-corpus")
def bench_export_corpus(
    out: Annotated[Path, typer.Option(help="SQL file to write")] = Path("bench/corpus/cp.sql"),
) -> None:
    """Write the corpus tables of DATABASE_URL as SQL inserts, for `tools serve --fake --corpus`."""
    from coliziune.bench.corpus import export_corpus

    with connect() as conn:
        counts = export_corpus(
            conn,
            out,
            header=[
                "Corpus snapshot for the benchmark, written by `coliziune bench export-corpus`.",
                "Serve it with `coliziune tools serve --fake --corpus " + out.as_posix() + " --http 8765`.",
            ],
        )
    typer.echo(f"wrote {out}: " + ", ".join(f"{n} {table}" for table, n in counts.items()))


@bench_app.command("build-golden")
def bench_build_golden(
    corpus: Annotated[Path, typer.Option(help="Corpus SQL file", exists=True)] = Path("bench/corpus/cp.sql"),
    out: Annotated[Path, typer.Option(help="Golden set to write")] = Path("bench/golden/main.jsonl"),
) -> None:
    """Build the golden set by script from a corpus snapshot, and write its dev/test split next to it."""
    from coliziune.bench.build import build_main
    from coliziune.bench.corpus import CorpusTables
    from coliziune.bench.golden import split_of, write_golden, write_split

    tables = CorpusTables(corpus)
    try:
        cases = build_main(tables)
    finally:
        tables.close()
    write_golden(out, cases)
    write_split(out.with_suffix(".split.tsv"), cases)
    test = sum(split_of(case.id) == "test" for case in cases)
    typer.echo(f"wrote {out}: {len(cases)} cases, {test} test, {len(cases) - test} dev")


QUICK_SUBSET = "4,2"
"""`bench run --quick`: four test cases with expected findings and two clean cases (golden.subset)."""


def _write_report(run_dirs: list[Path], out: Path, order: list[str]) -> None:
    from coliziune.bench.report import headline, load, render

    try:
        report = load(run_dirs, order)
    except ValueError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None
    charts = out.parent / out.stem
    out.write_text(render(report, charts, charts.name), encoding="utf-8", newline="\n")
    typer.echo(headline(report))
    typer.echo(f"wrote {out} and {charts}/")


@bench_app.command("run")
def bench_run(
    models: Annotated[str, typer.Option(help="Model ids from the registry, comma-separated")],
    modes: Annotated[str, typer.Option(help="Modes, comma-separated")] = "bare,rag,harness",
    golden: Annotated[Path, typer.Option(help="Golden set", exists=True)] = Path("bench/golden/main.jsonl"),
    split: Annotated[str, typer.Option(help="dev, test or all")] = "test",
    corpus: Annotated[
        Path,
        typer.Option(
            help="Corpus SQL file the cases are labelled on; a tool server is started over it "
            "unless --tools-url is given",
            exists=True,
        ),
    ] = Path("bench/corpus/cp.sql"),
    tools_url: Annotated[
        str | None,
        typer.Option(
            help="Use this running MCP tool server instead of starting one in memory: it must serve "
            "--corpus (e.g. loaded into Postgres) and the case change sets (tools serve --benchmark GOLDEN)"
        ),
    ] = None,
    run_id: Annotated[str | None, typer.Option(help="Run folder name; an existing run is resumed")] = None,
    repeats: Annotated[int, typer.Option(min=1, help="Runs per case, model and mode")] = 1,
    tool_budget: Annotated[int, typer.Option(min=0, help="Model tool calls in harness mode")] = 8,
    note: Annotated[
        str | None, typer.Option(help="Free text stored in meta.json, e.g. LM Studio version")
    ] = None,
    subset: Annotated[
        str | None,
        typer.Option(
            help="FINDINGS,CLEAN: only the first FINDINGS cases with expected findings and the first CLEAN "
            "clean cases of the split, in SHA-256 order of their ids (for a run on a time budget)"
        ),
    ] = None,
    shard_index: Annotated[int, typer.Option(min=0, help="This machine's shard, 0-based")] = 0,
    shard_count: Annotated[int, typer.Option(min=1, help="Machines sharing the cases")] = 1,
    verify_corpus: Annotated[
        bool,
        typer.Option(
            "--verify-corpus",
            help="Fingerprint the corpus in DATABASE_URL (bench snapshot) before and after the run; "
            "store it and refuse a run where it changed",
        ),
    ] = False,
    quick: Annotated[
        bool,
        typer.Option(
            "--quick",
            help=f"The demo preset: --split test --subset {QUICK_SUBSET} --run-id quick, then write "
            "docs/benchmark.md and its charts and print the headline table",
        ),
    ] = False,
) -> None:
    """Run models x modes x cases, resumable; results go to bench/runs/{run_id}/."""
    import asyncio
    from datetime import datetime

    from pydantic_ai.mcp import MCPToolset

    from coliziune.bench.runner import RUNS_DIR, CorpusToolServer, RunPlan, resolve_models, run
    from coliziune.harness.errors import ServiceUnavailable
    from coliziune.harness.registry import load_models

    if quick:
        split, subset, run_id = "test", subset or QUICK_SUBSET, run_id or "quick"
    mode_list = [m.strip() for m in modes.split(",") if m.strip()]
    unknown = [m for m in mode_list if m not in MODES]
    if unknown or split not in ("dev", "test", "all"):
        typer.echo(f"error: unknown mode {unknown} or split {split!r}", err=True)
        raise typer.Exit(1)
    registry = load_models()
    try:
        entries = resolve_models(registry, [m.strip() for m in models.split(",") if m.strip()])
    except ValueError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None
    run_dir = RUNS_DIR / (run_id or datetime.now().strftime("%Y%m%d-%H%M%S"))
    plan = RunPlan(
        run_dir=run_dir,
        golden=golden,
        models=entries,
        modes=cast(list[Mode], mode_list),
        split=cast(Any, split),
        repeats=repeats,
        tool_budget=tool_budget,
        corpus=corpus,
        tools=tools_url or "in-memory server over the corpus file (coliziune tools serve --fake)",
        hardware=registry.hardware,
        shard_index=shard_index,
        shard_count=shard_count,
        subset=cast(tuple[int, int], tuple(int(n) for n in subset.split(","))) if subset else None,
        extra_meta={"notes": note} if note else {},
    )

    def fingerprint() -> str:
        from coliziune.bench.snapshot import fingerprint_corpus

        with connect() as conn:
            return fingerprint_corpus(conn)[0]

    if verify_corpus:
        plan.extra_meta["corpus_fingerprint"] = fingerprint()
    typer.echo(f"run {run_dir}", err=True)

    def go(url: str) -> None:
        summary = asyncio.run(run(plan, lambda: MCPToolset(url), progress=lambda s: typer.echo(s, err=True)))
        typer.echo(f"done {summary.done}, skipped {summary.skipped} (already run), failed {summary.failed}")
        if verify_corpus and fingerprint() != plan.extra_meta["corpus_fingerprint"]:
            typer.echo("error: the corpus changed during the run; its results are not comparable", err=True)
            raise typer.Exit(1)
        if quick:
            _write_report([run_dir], Path("docs/benchmark.md"), [])

    try:
        if tools_url:
            go(tools_url)
        else:
            with CorpusToolServer(corpus, golden) as server:
                go(server.url)
    except ServiceUnavailable as error:
        typer.echo(f"error: {error}\nThe run stopped; run the same command again to resume.", err=True)
        raise typer.Exit(1) from None


@bench_app.command("report")
def bench_report(
    run_ids: Annotated[list[str], typer.Argument(help="Run ids under bench/runs to report on")],
    out: Annotated[Path, typer.Option(help="Report to write")] = Path("docs/benchmark.md"),
    models: Annotated[
        str | None,
        typer.Option(help="Model ids to report, comma-separated, in order; the first is the switch baseline"),
    ] = None,
) -> None:
    """Regenerate docs/benchmark.md and its charts from stored runs only."""
    from coliziune.bench.runner import RUNS_DIR

    run_dirs = [RUNS_DIR / run_id for run_id in run_ids]
    missing = [str(d) for d in run_dirs if not (d / "meta.json").is_file()]
    if missing:
        typer.echo(f"error: no run at {', '.join(missing)}", err=True)
        raise typer.Exit(1)
    _write_report(run_dirs, out, [m.strip() for m in (models or "").split(",") if m.strip()])


@bench_app.command("snapshot")
def bench_snapshot() -> None:
    """Fingerprint the corpus and index in DATABASE_URL; no proposal or user data is read."""
    import json

    from coliziune.bench.snapshot import fingerprint_corpus

    with connect() as conn:
        fingerprint, counts = fingerprint_corpus(conn)
    typer.echo(json.dumps({"fingerprint": fingerprint, "counts": counts}, indent=2))


# ---- ops: checks, bootstrap, the whole stack, demo data ---------------------------------------------------


@ops_app.command("check")
def ops_check(
    names: Annotated[
        list[str] | None, typer.Argument(help="Checks to run: db, model, tools, embeddings (default: all)")
    ] = None,
    model: Annotated[str | None, typer.Option(help="Model id (default: the registry's default)")] = None,
) -> None:
    """Check that the database, model, MCP tool server and embedding model answer. Exits 1 if not."""
    from coliziune.harness import load_models
    from coliziune.ops.checks import CHECKS, run_checks

    wanted = names or list(CHECKS)
    unknown = [n for n in wanted if n not in CHECKS]
    if unknown:
        raise typer.BadParameter(f"unknown check(s) {', '.join(unknown)}; known: {', '.join(CHECKS)}")
    results = run_checks(wanted, load_models, model)  # type: ignore[arg-type]
    for result in results:
        typer.echo(result.line())
    if not all(r.ok for r in results):
        raise typer.Exit(1)


@ops_app.command("bootstrap")
def ops_bootstrap(
    schedule: Annotated[Path, typer.Option(help="One-time steps", exists=True)] = Path(
        "config/bootstrap.yaml"
    ),
) -> None:
    """Fill a fresh machine once: the Criminal Code's base issue, the laws since 2019, corpus, index.

    Safe to run again; it continues where it stopped. Logged as a `bootstrap` pipeline_run.
    """
    import json

    from coliziune.ops.daily import BOOTSTRAP_JOB, load_schedule, run_daily

    with connect(autocommit=True) as conn:
        results = run_daily(conn, load_schedule(schedule), job=BOOTSTRAP_JOB)
    typer.echo(json.dumps(results, ensure_ascii=False, indent=2))
    if any(r["outcome"] == "failed" for r in results.values()):
        raise typer.Exit(1)


@ops_app.command("up")
def ops_up(
    worker: Annotated[
        bool, typer.Option("--worker", help="Also run the review worker (reviews run-queue --watch)")
    ] = False,
    tunnel: Annotated[bool, typer.Option("--tunnel", help="Also expose the API through ngrok")] = False,
    host: Annotated[str, typer.Option(help="Address the API listens on")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port of the API")] = 8000,
    watch: Annotated[float, typer.Option(help="Seconds between the worker's looks at the queue")] = 10,
    max_priority: Annotated[
        int | None, typer.Option(help="Worker runs reviews up to this priority (0: manual proposals only)")
    ] = 0,
    all_priorities: Annotated[
        bool, typer.Option("--all-priorities", help="Worker runs bill reviews too")
    ] = False,
    domain: Annotated[str | None, typer.Option(help="Static ngrok domain (default: NGROK_DOMAIN)")] = None,
) -> None:
    """Start the tool server, the API and optionally the worker and tunnel; Ctrl+C stops them all.

    The tool server listens where TOOLS_URL points. Each service must answer its health check before the
    next starts; their logs are streamed with a name prefix.
    """
    import time

    import httpx
    from dotenv import load_dotenv

    from coliziune.harness import load_models
    from coliziune.harness.retrieval import tools_url
    from coliziune.ops.checks import check_db, check_embeddings, check_model, check_tools
    from coliziune.ops.stack import Stack, StackError, names_width, plan

    load_dotenv()
    db = check_db()
    typer.echo(db.line())
    if not db.ok:
        raise typer.Exit(1)
    for check in (check_model(load_models()), check_embeddings()):
        typer.echo(check.line() + ("" if check.ok else "  (reviews will wait in the queue until it answers)"))

    url = tools_url()
    services = plan(
        tools_url=url,
        api_host=host,
        api_port=port,
        worker=worker,
        watch_seconds=watch,
        max_priority=None if all_priorities else max_priority,
        tunnel=tunnel,
        domain=domain or os.environ.get("NGROK_DOMAIN") or None,
    )
    stack = Stack(echo=typer.echo)
    stack.width = names_width(services)
    health = f"http://{services[1].port[0] if services[1].port else host}:{port}/api/v1/health"

    def api_ready() -> bool:
        try:
            return httpx.get(health, timeout=10).status_code == 200
        except httpx.HTTPError:
            return False

    code = 0
    try:
        for service in services:
            started = time.monotonic()
            running = stack.start(service)
            probes = {
                "tools": lambda: check_tools(url, timeout=3).ok,
                "api": api_ready,
                "worker": lambda since=started: time.monotonic() - since > 3,
                "tunnel": lambda r=running: any(line.startswith("tunnel up") for line in r.lines),
            }
            if not stack.wait_ready(running, probes[service.name]):
                typer.echo(f"error: {service.name} did not come up; its log is above", err=True)
                code = 1
                return
            typer.echo(f"up: {service.name} (pid {running.process.pid}) {service.url or ''}".rstrip())
        typer.echo("")
        typer.echo(f"tools   {url}")
        typer.echo(f"API     http://127.0.0.1:{port}/api/v1  (docs: /api/v1/docs, health: /api/v1/health)")
        if stack.tunnel_url:
            typer.echo(f"public  {stack.tunnel_url}/api/v1  (send the ngrok-skip-browser-warning header)")
        if worker:
            typer.echo(
                f"worker  reviews run-queue every {watch:g}s" + ("" if all_priorities else " (manual)")
            )
        typer.echo("stack up; press Ctrl+C to stop everything")
        done = stack.wait()
        typer.echo(f"error: {done.service.name} exited with code {done.process.returncode}", err=True)
        code = 1
    except StackError as error:
        typer.echo(f"error: {error}", err=True)
        code = 1
    except KeyboardInterrupt:
        typer.echo("stopping")
    finally:
        for name, pid, exit_code in stack.stop():
            typer.echo(f"stopped {name} (pid {pid}, exit {exit_code})")
        if code:
            raise typer.Exit(code)


@ops_app.command("seed-demo")
def ops_seed_demo(
    rotate_tokens: Annotated[
        bool,
        typer.Option("--rotate-tokens", help="Give the demo members new tokens (the old ones stop working)"),
    ] = False,
    model: Annotated[
        str | None, typer.Option(help="Model id for the reviews (default: the registry's)")
    ] = None,
) -> None:
    """Demo members and manual proposals on the current Criminal Code, with their reviews queued. Idempotent.

    Member tokens are printed only when a member is created (or with --rotate-tokens).
    """
    from coliziune.harness import load_models
    from coliziune.ops.demo import DemoError, seed

    model_id = _model_id(load_models(), model)
    with connect() as conn:
        try:
            report = seed(conn, model_id, rotate_tokens=rotate_tokens)
        except DemoError as error:
            conn.rollback()
            typer.echo(f"error: {error}", err=True)
            raise typer.Exit(1) from None
        conn.commit()
    for line in report:
        typer.echo(line)
