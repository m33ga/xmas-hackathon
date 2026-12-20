"""Chunks, full-text vectors and embeddings; the embedding client against a fake server."""

import json
import math
from datetime import date

import httpx
import pytest

from coliziune.corpus.index import chunk_label, index_corpus
from coliziune.corpus.parse import Provision
from coliziune.corpus.store import ActRecord, replace_act
from coliziune.db import apply_migrations, connect
from coliziune.embeddings import DIMENSIONS, EmbeddingError, HttpEmbedder, as_pgvector, normalised


def test_chunk_label_names_the_law_the_units_and_the_caption() -> None:
    assert (
        chunk_label("md/cp/art-16/alin-2", "Codul penal", "Clasificarea infracțiunilor")
        == "Codul penal, art. 16 alin. (2), Clasificarea infracțiunilor"
    )
    assert chunk_label("md/cp/art-134-1", "Codul penal", None) == "Codul penal, art. 134¹"
    assert chunk_label("md/cp/art-2/alin-1-1/lit-b", "CP", "X") == "CP, art. 2 alin. (1¹) lit. b), X"


def test_vectors_are_normalised_and_written_for_pgvector() -> None:
    assert normalised([3.0, 4.0]) == [0.6, 0.8]
    assert normalised([0.0, 0.0]) == [0.0, 0.0]
    assert as_pgvector([0.5, -0.25]) == "[0.5,-0.25]"


def _server(handler) -> HttpEmbedder:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return HttpEmbedder("http://embed.test/v1", "bge-m3", http=http, batch_size=2)


def test_embedder_batches_and_keeps_the_order() -> None:
    batches: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.path == "/v1/embeddings" and body["model"] == "bge-m3"
        batches.append(body["input"])
        data = [
            {"index": i, "embedding": [float(len(t))] + [0.0] * (DIMENSIONS - 1)}
            for i, t in enumerate(body["input"])
        ]
        return httpx.Response(200, json={"data": list(reversed(data))})

    with _server(handler) as embedder:
        vectors = embedder.embed(["a", "bb", "ccc"])
    assert batches == [["a", "bb"], ["ccc"]]
    assert [v[0] for v in vectors] == [1.0, 1.0, 1.0]  # normalised, in input order
    assert all(len(v) == DIMENSIONS for v in vectors)


def test_embedder_errors() -> None:
    too_large = _server(lambda r: httpx.Response(400, json={"error": "too large"}))
    with too_large as embedder, pytest.raises(EmbeddingError, match="HTTP 400"):
        embedder.embed(["x"])
    one_number = _server(lambda r: httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0]}]}))
    with one_number as embedder, pytest.raises(EmbeddingError, match="1024 dimensions"):
        embedder.embed(["x"])

    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with _server(unreachable) as embedder, pytest.raises(EmbeddingError, match="unreachable"):
        embedder.embed(["x"])


class FakeEmbedder:
    """A deterministic 1024-dimension vector per text, from its length."""

    def __init__(self) -> None:
        self.texts: list[str] = []

    def embed(self, texts):
        self.texts += texts
        return [
            normalised([1.0 + len(t) % 7] + [math.sin(len(t) + k) for k in range(DIMENSIONS - 1)])
            for t in texts
        ]


ACT = ActRecord("cp", "code", None, None, None, None, None, "Codul penal", None)
PROVISIONS = [
    Provision(
        "md/cp/art-16", None, 16, "Clasificarea", "Articolul 16. Clasificarea\n(1) a\n(2) până la 2 ani", ""
    ),
    Provision("md/cp/art-16/alin-1", "md/cp/art-16", 1, None, "(1) a", "(1) a"),
    Provision("md/cp/art-16/alin-2", "md/cp/art-16", 2, None, "(2) până la 2 ani", "(2) până la 2 ani"),
    Provision("md/cp/art-16/alin-2/lit-a", "md/cp/art-16/alin-2", 1, None, "a) o literă", "a) o literă"),
    Provision(
        "md/cp/art-8", None, 8, "Timpul", "Articolul 8. Timpul\nTextul articolului.", "Textul articolului."
    ),
]


@pytest.fixture
def conn():
    with connect() as connection:
        apply_migrations(connection)
        connection.commit()
        connection.execute("select 1")  # outer transaction: everything below is rolled back
        replace_act(connection, ACT, PROVISIONS, [], date(2009, 4, 14))
        yield connection
        connection.rollback()


@pytest.mark.integration
def test_one_chunk_per_paragraph_with_a_label(conn) -> None:
    embedder = FakeEmbedder()
    stats = index_corpus(conn, embedder, act="cp")
    rows = conn.execute("select provision_id, text from chunk order by provision_id").fetchall()
    assert [pid for pid, _ in rows] == ["md/cp/art-16/alin-1", "md/cp/art-16/alin-2", "md/cp/art-8"]
    assert stats.chunks == 3
    assert (
        dict(rows)["md/cp/art-16/alin-2"] == "Codul penal, art. 16 alin. (2), Clasificarea\n(2) până la 2 ani"
    )
    assert dict(rows)["md/cp/art-8"].startswith("Codul penal, art. 8, Timpul\nArticolul 8. Timpul")
    found = conn.execute(
        "select provision_id from chunk where tsv @@ plainto_tsquery('ro_unaccent', ro_fold('pînă'))"
    ).fetchall()
    assert found == [("md/cp/art-16/alin-2",)]
    dims = conn.execute("select vector_dims(embedding) from chunk limit 1").fetchone()[0]
    assert dims == DIMENSIONS


@pytest.mark.integration
def test_changed_only_indexes_versions_without_a_chunk(conn) -> None:
    index_corpus(conn, FakeEmbedder(), act="cp")
    conn.execute("delete from chunk where provision_id = 'md/cp/art-8'")
    embedder = FakeEmbedder()
    stats = index_corpus(conn, embedder, act="cp", changed_only=True)
    assert stats.chunks == 1 and stats.reused == 1 and embedder.texts == []  # its vector was cached
    assert index_corpus(conn, FakeEmbedder(), act="cp", changed_only=True).chunks == 0


@pytest.mark.integration
def test_a_rebuild_does_not_make_the_index_embed_unchanged_text_again(conn) -> None:
    first = FakeEmbedder()
    assert index_corpus(conn, first, act="cp").embedded == 3
    replace_act(conn, ACT, PROVISIONS, [], date(2009, 4, 14))  # a rebuild drops every chunk
    assert conn.execute("select count(*) from chunk").fetchone()[0] == 0
    again = FakeEmbedder()
    stats = index_corpus(conn, again, act="cp", changed_only=True)
    assert (stats.chunks, stats.reused, stats.embedded, again.texts) == (3, 3, 0, [])
    assert conn.execute("select count(*) from chunk").fetchone()[0] == 3
