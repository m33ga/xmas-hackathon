"""`PostgresStore` must answer like `MemoryStore`: the same corpus fixture, loaded into Postgres, gives the
same tool results. Everything runs in one transaction that is rolled back, so a database holding the real
Criminal Code is left as it was."""

import asyncio
import dataclasses
from collections.abc import Callable, Iterator
from datetime import date
from typing import Any

import psycopg
import pytest
from psycopg.types.json import Jsonb
from pydantic_ai.mcp import MCPToolset

from coliziune.contracts import AmendmentOp, ChangeSet, ProvisionId
from coliziune.db import apply_migrations, connect
from coliziune.embeddings import EmbeddingError, as_pgvector
from coliziune.harness.prompts import citation
from coliziune.harness.retrieval import parse_hits, queries
from coliziune.tools.checks.run import run_checks
from coliziune.tools.citing import who_cites
from coliziune.tools.definitions import get_definitions
from coliziune.tools.errors import ProvisionNotFound, SearchUnavailable
from coliziune.tools.lookup import get_article, get_history, get_provision, list_acts
from coliziune.tools.postgres import PostgresStore
from coliziune.tools.search import search_semantic, search_text
from coliziune.tools.server import postgres_server
from coliziune.tools.store import FIXTURE_CORPUS_PATH, inherited_heading
from tests.tools.examples import BASE, ROOT, TODAY, TrigramEmbedder, fixture_store

pytestmark = pytest.mark.integration

NEW_IDS = ["md/cp/art-999", "md/cp/art-326/alin-4", "md/cp/art-60/alin-9"]
"""Ids the corpus fixture does not have: unknown, and new units inside known articles."""
IDS = sorted(fixture_store().provisions) + NEW_IDS
EMBEDDER = TrigramEmbedder()
PENALTY_CUT = ROOT / "tests" / "fixtures" / "changesets" / "manual-cp-326-penalty-cut.json"


def _empty_criminal_code(conn: psycopg.Connection) -> None:
    ids = "select id from provision where act_id = 'cp'"
    conn.execute(f"delete from chunk where provision_id in ({ids})")
    conn.execute(f"delete from reference where from_provision in ({ids}) or to_provision in ({ids})")
    conn.execute(f"delete from provision_version where provision_id in ({ids})")
    conn.execute("delete from provision where act_id = 'cp'")
    conn.execute("delete from act where id = 'cp'")


def _index_fixture(conn: psycopg.Connection) -> None:
    """Chunks as workstream 1 builds them (#38): one per alineat, or per article without alineate,
    labelled with law, units and heading, and embedded with `TrigramEmbedder` in place of bge-m3."""
    memory = fixture_store()
    for pid, provision in memory.provisions.items():
        units = ProvisionId.parse(pid).units
        has_alineate = any(ProvisionId.parse(c.id).leaf.kind == "alin" for c in memory.children(pid))
        if not (units[-1].kind == "alin" or (len(units) == 1 and not has_alineate)):
            continue
        version = memory.versions[pid][-1]
        text = f"{citation(pid)}, {inherited_heading(memory, provision)}\n{version.text}"
        [vector] = EMBEDDER.embed([text])
        conn.execute(
            "insert into chunk (provision_id, valid_from, text, tsv, embedding) values"
            " (%s, %s, %s, to_tsvector('ro_unaccent', ro_fold(%s)), %s::vector)",
            (pid, version.valid_from, text, text, as_pgvector(vector)),
        )


@pytest.fixture(scope="module")
def conn() -> Iterator[psycopg.Connection]:
    sql = FIXTURE_CORPUS_PATH.read_text(encoding="utf-8")
    body = "\n".join(line for line in sql.splitlines() if line.strip().lower() not in ("begin;", "commit;"))
    with connect() as connection:
        apply_migrations(connection)
        connection.commit()
        try:
            _empty_criminal_code(connection)
            connection.execute(body)
            _index_fixture(connection)
            yield connection
        finally:
            connection.rollback()


@pytest.fixture
def store(conn: psycopg.Connection) -> PostgresStore:
    return PostgresStore(conn, EMBEDDER)


def outcome(tool: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """The tool result, or the not-found message, so a missing provision compares like a result."""
    try:
        return tool(*args, **kwargs)
    except ProvisionNotFound as error:
        return f"not found: {error}"


@pytest.mark.parametrize("pid", IDS)
@pytest.mark.parametrize("as_of", [TODAY, date(2009, 4, 13)], ids=["today", "before-2009"])
def test_get_provision_matches_the_memory_store(store: PostgresStore, pid: str, as_of: date):
    assert outcome(get_provision, store, pid, as_of) == outcome(get_provision, fixture_store(), pid, as_of)


@pytest.mark.parametrize("pid", IDS)
def test_who_cites_matches_the_memory_store(store: PostgresStore, pid: str):
    assert outcome(who_cites, store, pid, TODAY) == outcome(who_cites, fixture_store(), pid, TODAY)


def test_children_follow_the_order_of_the_law(store: PostgresStore):
    assert [p.id for p in store.children("md/cp/art-95")] == [
        "md/cp/art-95/alin-1",
        "md/cp/art-95/alin-2",
        "md/cp/art-95/alin-4",
    ]


@pytest.mark.parametrize(
    ("as_of", "text"),
    [
        pytest.param(BASE, "old", id="first-day"),
        pytest.param(date(2011, 12, 31), "old", id="day-before-valid-to"),
        pytest.param(date(2012, 1, 1), "new", id="valid-to-is-the-next-start"),
        pytest.param(TODAY, "new", id="in-force"),
    ],
)
def test_version_at_picks_the_version_in_force(conn: psycopg.Connection, as_of: date, text: str):
    pid = "md/cp/art-326/alin-1"
    with conn.transaction(force_rollback=True):
        conn.execute(
            "update provision_version set valid_to = '2012-01-01', text = 'old' where provision_id = %s",
            (pid,),
        )
        conn.execute(
            "insert into provision_version (provision_id, valid_from, text, content_hash)"
            " values (%s, '2012-01-01', 'new', 'h')",
            (pid,),
        )

        version = PostgresStore(conn).version_at(pid, as_of)

    assert version is not None
    assert version.text == text


def found(store: PostgresStore, query: str, **kwargs: Any) -> list[str]:
    kwargs.setdefault("as_of", TODAY)
    return [hit.id for hit in search_text(store, query, **kwargs)]


def test_search_finds_alineate_by_the_heading_of_their_article(store: PostgresStore):
    assert all(
        pid.startswith(("md/cp/art-60/", "md/cp/art-97/")) for pid in found(store, "prescripție", limit=4)
    )


def test_search_ignores_diacritics_and_the_old_spelling(store: PostgresStore):
    new = found(store, "până la 3 ani")

    assert new == found(store, "pînă la 3 ani")
    assert new[0] == "md/cp/art-326/alin-1"
    assert found(store, "persoana grav bolnava", limit=3) == [
        "md/cp/art-95/alin-2",
        "md/cp/art-95/alin-1",
        "md/cp/art-95/alin-4",
    ]


def test_search_takes_the_harness_queries_word_by_word(store: PostgresStore):
    change_set = ChangeSet.model_validate_json(PENALTY_CUT.read_text(encoding="utf-8"))
    [query] = queries(change_set)  # a citation and a whole new paragraph

    assert found(store, query)[0] == "md/cp/art-326/alin-1"


def test_search_hit_has_version_heading_and_snippet(store: PostgresStore):
    [hit] = search_text(store, "trafic de influență", as_of=TODAY, limit=1)

    assert hit.version == "md/cp/art-326/alin-1@2009-04-14"
    assert hit.heading == "Traficul de influență"
    assert "influență" in hit.snippet
    assert hit.score > 0


def test_search_filters_and_limits(store: PostgresStore):
    assert len(found(store, "prescripție", limit=2)) == 2
    assert found(store, "prescripție", act="cc") == []
    assert found(store, "prescripție", as_of=date(2009, 4, 13)) == []
    assert found(store, " , . ") == []


def test_search_skips_versions_no_longer_in_force(conn: psycopg.Connection):
    pid = "md/cp/art-326/alin-1"
    with conn.transaction(force_rollback=True):
        conn.execute("update provision_version set valid_to = '2010-01-01' where provision_id = %s", (pid,))

        assert pid not in found(PostgresStore(conn), "trafic de influență")
        assert pid in found(PostgresStore(conn), "trafic de influență", as_of=date(2009, 12, 31))


def similar(store: PostgresStore, query: str, **kwargs: Any) -> list[str]:
    kwargs.setdefault("as_of", TODAY)
    return [hit.id for hit in search_semantic(store, query, **kwargs)]


def test_semantic_search_ranks_the_closest_chunks_first(store: PostgresStore):
    assert similar(store, "persoana bolnava psihic eliberata de pedeapsa")[0] == "md/cp/art-95/alin-1"
    assert similar(store, "trafic de influenta asupra unui functionar")[0].startswith("md/cp/art-326/")


def test_semantic_hit_has_version_heading_and_the_start_of_the_text(store: PostgresStore):
    [hit] = search_semantic(store, "persoana bolnava psihic eliberata de pedeapsa", as_of=TODAY, limit=1)

    assert hit.version == "md/cp/art-95/alin-1@2009-04-14"
    assert hit.heading == "Liberarea de la executarea pedepsei a persoanelor grav bolnave"
    assert hit.snippet.startswith("(1) Persoana care")
    assert 0 < hit.score <= 1


def test_semantic_search_filters_and_limits(store: PostgresStore):
    assert len(similar(store, "prescripția", limit=3)) == 3
    assert similar(store, "prescripția", act="cc") == []
    assert similar(store, "prescripția", as_of=date(2009, 4, 13)) == []
    assert similar(store, "   ") == []


class DownEmbedder:
    def embed(self, texts: Any) -> list[list[float]]:
        raise EmbeddingError("embedding server at http://127.0.0.1:8081/v1 unreachable")


@pytest.mark.parametrize(
    ("embedder", "message"),
    [
        pytest.param(None, "no embedding model", id="not-configured"),
        pytest.param(DownEmbedder(), "unreachable", id="server-down"),
    ],
)
def test_semantic_search_says_why_it_cannot_run(conn: psycopg.Connection, embedder: Any, message: str):
    with pytest.raises(SearchUnavailable, match=message):
        search_semantic(PostgresStore(conn, embedder), "prescripția", as_of=TODAY)


def test_postgres_server_answers_over_mcp(conn: psycopg.Connection):
    async def run() -> Any:
        async with MCPToolset(postgres_server(conn, EMBEDDER)) as toolset:
            provision = await toolset.direct_call_tool("get_provision", {"id": "md/cp/art-60/alin-1/lit-c"})
            similar = await toolset.direct_call_tool("search_semantic", {"query": "persoana bolnava psihic"})
            return provision, similar

    provision, similar = asyncio.run(run())

    assert provision["text"] == "c) 15 ani de la săvîrșirea unei infracțiuni grave;"
    assert parse_hits(similar)[0].id.startswith("md/cp/art-95/")


def test_change_sets_and_checks_from_the_change_set_table(conn: psycopg.Connection):
    change_set = ChangeSet.model_validate_json(PENALTY_CUT.read_text(encoding="utf-8"))
    harsher = change_set.model_copy(
        update={
            "revision": 2,
            "ops": [
                change_set.ops[0].model_copy(
                    update={"op": "substitute", "find": "pînă la 3 ani", "text": "pînă la 7 ani"}
                )
            ],
        }
    )
    with conn.transaction(force_rollback=True):
        for revision in (change_set, harsher):
            conn.execute(
                "insert into change_set (id, revision, body, created_at) values (%s, %s, %s, now())",
                (revision.id, revision.revision, Jsonb(revision.model_dump(mode="json"))),
            )
        store = PostgresStore(conn)

        assert store.change_set(change_set.id) == harsher
        assert store.change_set(change_set.id, 1) == change_set
        assert store.change_set("manual-none") is None
        kinds = [finding.kind for finding in run_checks(store, change_set.id)]

    assert kinds == ["category_change", "limitation_change"]


ARTICLES = [*sorted({ProvisionId.parse(pid).units[0].value for pid in fixture_store().provisions}), "999"]
TERMS = ["infracțiuni ușoare", "infracțiuni grave", "infractiunii deosebit de grave", "pisică"]


@pytest.mark.parametrize("article", ARTICLES)
def test_get_article_matches_the_memory_store(store: PostgresStore, article: str):
    assert outcome(get_article, store, "cp", article, TODAY) == outcome(
        get_article, fixture_store(), "cp", article, TODAY
    )


@pytest.mark.parametrize("pid", IDS)
def test_get_history_matches_the_memory_store(store: PostgresStore, pid: str):
    assert outcome(get_history, store, pid) == outcome(get_history, fixture_store(), pid)


def test_list_acts_matches_the_memory_store(store: PostgresStore):
    assert list_acts(store) == list_acts(fixture_store())
    assert list_acts(store, kind="law") == []


@pytest.mark.parametrize("term", TERMS)
def test_get_definitions_matches_the_memory_store(store: PostgresStore, term: str):
    assert get_definitions(store, term, as_of=TODAY) == get_definitions(fixture_store(), term, as_of=TODAY)


@pytest.mark.parametrize("target", ["md/cp/art-16/alin-2", "md/cp/art-16/alin-4", "md/cp/art-16"])
def test_undefined_terms_match_the_memory_store(conn: psycopg.Connection, target: str):
    base = ChangeSet.model_validate_json(PENALTY_CUT.read_text(encoding="utf-8"))
    repeal = base.model_copy(
        update={"revision": 9, "ops": [AmendmentOp(target=target, op="repeal", confidence="rule")]}
    )
    memory = dataclasses.replace(fixture_store(), change_sets={repeal.id: [repeal]})
    with conn.transaction(force_rollback=True):
        conn.execute(
            "insert into change_set (id, revision, body, created_at) values (%s, %s, %s, now())",
            (repeal.id, repeal.revision, Jsonb(repeal.model_dump(mode="json"))),
        )

        in_postgres = run_checks(PostgresStore(conn), repeal.id)

    assert in_postgres == run_checks(memory, repeal.id)
    assert in_postgres and all(finding.kind == "undefined_term" for finding in in_postgres)
