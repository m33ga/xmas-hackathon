"""The MCP tool server (contract 5) over a corpus `Store`.

`build_server` registers the tools on an MCP server. `postgres_server` serves the corpus in Postgres;
`fake_server` serves the WS1 corpus fixture from memory, for tests and demos without Postgres. Start one
with `coliziune tools serve` (add `--fake` for the second).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import psycopg
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ValidationError

from coliziune.contracts import (
    DEFAULT_MAX_CHARS,
    ActSummary,
    ApplyResult,
    ArticleView,
    ChangeSet,
    CitingHit,
    DefinitionHit,
    Finding,
    HistoryEntry,
    ProvisionView,
    SearchHit,
)
from coliziune.embeddings import Embedder
from coliziune.tools import changes, citing, definitions, lookup, search
from coliziune.tools.checks.run import run_checks as checks_on
from coliziune.tools.errors import ChangeSetNotFound, ProvisionNotFound, SearchUnavailable
from coliziune.tools.postgres import PostgresStore
from coliziune.tools.store import (
    FIXTURE_CHANGE_SETS_PATH,
    FIXTURE_CORPUS_PATH,
    Store,
    load_benchmark_change_sets,
    load_change_sets,
    load_sql_fixture,
)

SERVER_NAME = "coliziune-tools"
INSTRUCTIONS = (
    "Tools over the laws of the Republic of Moldova in force on a date. Provision ids look like "
    "md/cp/art-326/alin-1 (Criminal Code art. 326 alin. (1)). Every result carries version ids "
    "({provision_id}@{valid_from}); cite those. Dates are ISO (YYYY-MM-DD); as_of defaults to today."
)


def build_server(store: Store, name: str = SERVER_NAME) -> MCPServer:
    """An MCP server with the tools of contract 5 that read `store`."""
    server = MCPServer(name, instructions=INSTRUCTIONS)

    @server.tool()
    def get_provision(
        id: str, as_of: date | None = None, max_chars: int = DEFAULT_MAX_CHARS
    ) -> ProvisionView:
        """The text of one provision in force on `as_of`, with the ids of the units inside it."""
        with _tool_errors():
            return lookup.get_provision(store, id, as_of, max_chars)

    @server.tool()
    def get_article(
        act: str, article: str, as_of: date | None = None, max_chars: int = DEFAULT_MAX_CHARS
    ) -> ArticleView:
        """A whole article in force on `as_of` with every unit inside it, for example act "cp", article
        "326" or "106¹". Each unit's text is cut to `max_chars`."""
        with _tool_errors():
            return lookup.get_article(store, act, article, as_of, max_chars)

    @server.tool()
    def get_history(id: str, max_chars: int = DEFAULT_MAX_CHARS) -> list[HistoryEntry]:
        """Every version of a provision, oldest first, with the act that amended it."""
        with _tool_errors():
            return lookup.get_history(store, id, max_chars)

    @server.tool()
    def get_definitions(
        term: str, act: str | None = None, as_of: date | None = None, limit: int = definitions.DEFAULT_LIMIT
    ) -> list[DefinitionHit]:
        """The provisions that define a term ("Prin X se înțelege ...", "X se consideră ..."), closest
        terms first. Other forms of the words match: "persoanei publice" finds "persoană publică"."""
        with _tool_errors():
            return definitions.get_definitions(store, term, act, as_of, limit)

    @server.tool()
    def list_acts(kind: str | None = None) -> list[ActSummary]:
        """The corpus map: every act (or every act of one kind, such as "code") and its provisions."""
        with _tool_errors():
            return lookup.list_acts(store, kind)

    @server.tool()
    def who_cites(id: str, as_of: date | None = None, limit: int = citing.DEFAULT_LIMIT) -> list[CitingHit]:
        """Provisions in force on `as_of` that cite this provision, the article around it or a unit inside
        it, with the citation as written and the text around it."""
        with _tool_errors():
            return citing.who_cites(store, id, as_of, limit)

    @server.tool()
    def search_text(
        query: str, act: str | None = None, as_of: date | None = None, limit: int = search.DEFAULT_LIMIT
    ) -> list[SearchHit]:
        """Full-text search over the provisions in force on `as_of`, best first. Diacritics are optional.
        `act` limits the search to one act, for example cp (Criminal Code)."""
        with _tool_errors():
            return search.search_text(store, query, act, as_of, limit)

    @server.tool()
    def search_semantic(
        query: str, act: str | None = None, as_of: date | None = None, limit: int = search.DEFAULT_LIMIT
    ) -> list[SearchHit]:
        """Search by meaning over the provisions in force on `as_of`, most similar first: finds provisions
        that say the same thing in other words. `act` limits the search to one act, for example cp."""
        with _tool_errors():
            return search.search_semantic(store, query, act, as_of, limit)

    @server.tool()
    def get_change_set(id: str, revision: int | None = None) -> ChangeSet:
        """A stored change set (contract 4): its base date and its amendment operations. Latest revision
        unless `revision` is given."""
        with _tool_errors():
            return changes.get_change_set(store, id, revision)

    @server.tool()
    def apply_change_set(id: str, provision_id: str, max_chars: int = DEFAULT_MAX_CHARS) -> ApplyResult:
        """The text of one target of the change set on its base date (`before`) and after its operations
        (`after`). `before` is null for a new unit; `after` is empty for a repealed one."""
        with _tool_errors():
            return changes.apply_change_set(store, id, provision_id, max_chars)

    @server.tool()
    def run_checks(change_set_id: str) -> list[Finding]:
        """Rule-based findings on the change set (contract 6): offence category (art. 16) and limitation
        period (art. 60) changes, each citing the provisions it rests on."""
        with _tool_errors():
            return checks_on(store, change_set_id)

    return server


def postgres_server(
    conn: psycopg.Connection, embedder: Embedder | None = None, benchmark: Path | None = None
) -> MCPServer:
    """The tool server over the corpus in Postgres. Give it an autocommit connection, so every call sees
    the corpus as the daily sync left it; `embedder` must be the model that embedded the chunks."""
    return build_server(
        PostgresStore(conn, embedder, load_benchmark_change_sets(benchmark) if benchmark else None)
    )


def fake_server(
    corpus: Path = FIXTURE_CORPUS_PATH,
    change_sets: Path = FIXTURE_CHANGE_SETS_PATH,
    benchmark: Path | None = None,
) -> MCPServer:
    """The tool server over a corpus SQL fixture and change set fixtures, held in memory."""
    store = load_sql_fixture(corpus)
    store.change_sets = load_change_sets(change_sets) if change_sets.is_dir() else {}
    if benchmark:
        store.change_sets.update(load_benchmark_change_sets(benchmark))
    return build_server(store, name=f"{SERVER_NAME}-fake")


@contextmanager
def _tool_errors() -> Iterator[None]:
    """Turn the errors a caller can fix or should know about into tool errors, so the model reads them.

    A `ValidationError` is a `ValueError` too, but here it means the server built a result that breaks a
    contract, from bad corpus data: that is a crash, logged with its traceback, not the caller's mistake.
    """
    try:
        yield
    except ValidationError:
        raise
    except (ChangeSetNotFound, ProvisionNotFound, SearchUnavailable, ValueError) as error:
        raise ToolError(str(error)) from error
