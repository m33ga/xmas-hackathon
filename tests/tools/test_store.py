from datetime import date

import pytest

from coliziune.contracts import ProvisionVersion
from coliziune.tools.store import MemoryStore, Provision, document_order, enclosing_ids, load_sql_fixture
from tests.tools.examples import BASE, TODAY, fixture_store, small_store


@pytest.fixture
def store() -> MemoryStore:
    return fixture_store()


def test_fixture_corpus_is_loaded(store: MemoryStore):
    assert list(store.acts) == ["cp"]
    assert store.acts["cp"].title == "Codul penal al Republicii Moldova"
    assert len(store.provisions) == 43
    assert sum(len(versions) for versions in store.versions.values()) == 43
    assert len(store.references) == 10


def test_texts_keep_newlines_and_old_spelling(store: MemoryStore):
    text = store.versions["md/cp/art-60/alin-1"][0].text

    assert text.startswith("(1) Persoana se liberează de răspundere penală")
    assert "\nc) 15 ani de la săvîrșirea unei infracțiuni grave;" in text


def test_references_point_to_provisions(store: MemoryStore):
    cites_art_60 = [r for r in store.references if r.to_provision == "md/cp/art-60"]

    assert [(r.from_provision, r.from_valid_from, r.citation) for r in cites_art_60] == [
        ("md/cp/art-95/alin-4", BASE, "art.60 și 97")
    ]


def test_version_at_today_is_the_2009_text(store: MemoryStore):
    version = store.version_at("md/cp/art-16/alin-4", TODAY)

    assert version is not None
    assert version.version_id == "md/cp/art-16/alin-4@2009-04-14"


@pytest.mark.parametrize(
    ("provision_id", "as_of"),
    [
        pytest.param("md/cp/art-16/alin-4", date(2009, 4, 13), id="before-the-republication"),
        pytest.param("md/cp/art-999", TODAY, id="unknown-provision"),
    ],
)
def test_version_at_gives_none(store: MemoryStore, provision_id: str, as_of: date):
    assert store.version_at(provision_id, as_of) is None


def test_children_follow_the_order_of_the_law(store: MemoryStore):
    assert [p.id for p in store.children("md/cp/art-16")] == [f"md/cp/art-16/alin-{n}" for n in range(1, 7)]


def test_children_skip_units_repealed_before_2009(store: MemoryStore):
    assert [p.id for p in store.children("md/cp/art-95")] == [
        "md/cp/art-95/alin-1",
        "md/cp/art-95/alin-2",
        "md/cp/art-95/alin-4",
    ]


def test_children_of_a_leaf_are_empty(store: MemoryStore):
    assert store.children("md/cp/art-60/alin-1/lit-a") == []


def test_fixture_may_skip_rows_already_loaded(tmp_path):
    sql = tmp_path / "corpus.sql"
    row = "insert into act (id, kind, title) values ('cp', 'code', 'Codul penal')"
    sql.write_text(f"{row};\n{row} on conflict (id) do nothing;\n", encoding="utf-8")

    assert list(load_sql_fixture(sql).acts) == ["cp"]


def test_small_store_orders_articles_like_the_corpus():
    def version(pid: str) -> ProvisionVersion:
        return ProvisionVersion(provision_id=pid, valid_from=BASE, text="...", content_hash=pid)

    store = small_store(version("md/cp/art-97"), version("md/cp/art-60"), version("md/cp/art-60/alin-1"))

    assert document_order(store, "md/cp/art-60") < document_order(store, "md/cp/art-97")
    assert store.provisions["md/cp/art-60"].ordinal == 60
    assert store.provisions["md/cp/art-60/alin-1"].ordinal == 1


def test_enclosing_ids_innermost_first():
    assert enclosing_ids("md/cp/art-60/alin-1/lit-c") == [
        "md/cp/art-60/alin-1/lit-c",
        "md/cp/art-60/alin-1",
        "md/cp/art-60",
    ]


def test_references_around_include_the_article_and_the_units_inside(store: MemoryStore):
    targets = {r.to_provision for r in store.references_around("md/cp/art-60/alin-1")}

    assert targets == {"md/cp/art-60/alin-1", "md/cp/art-60"}


def two_versions() -> MemoryStore:
    pid = "md/cp/art-326/alin-1"
    old = ProvisionVersion(
        provision_id=pid, valid_from=BASE, valid_to=date(2012, 1, 1), text="old", content_hash="a"
    )
    new = ProvisionVersion(provision_id=pid, valid_from=date(2012, 1, 1), text="new", content_hash="b")
    provision = Provision(id=pid, act_id="cp", parent_id="md/cp/art-326", ordinal=1)
    return MemoryStore(acts={}, provisions={pid: provision}, versions={pid: [old, new]}, references=[])


@pytest.mark.parametrize(
    ("as_of", "text"),
    [
        pytest.param(BASE, "old", id="first-day"),
        pytest.param(date(2011, 12, 31), "old", id="day-before-valid-to"),
        pytest.param(date(2012, 1, 1), "new", id="valid-to-is-the-next-start"),
        pytest.param(TODAY, "new", id="in-force"),
    ],
)
def test_version_at_picks_the_version_in_force(as_of: date, text: str):
    version = two_versions().version_at("md/cp/art-326/alin-1", as_of)

    assert version is not None
    assert version.text == text
