from datetime import date

import pytest

from coliziune.contracts import ProvisionVersion
from coliziune.tools.errors import ProvisionNotFound
from coliziune.tools.lookup import get_provision
from tests.tools.examples import BASE, TODAY, fixture_store, small_store


def test_get_provision_of_an_alineat():
    view = get_provision(fixture_store(), "md/cp/art-16/alin-4", as_of=TODAY)

    assert view.id == "md/cp/art-16/alin-4"
    assert view.version == "md/cp/art-16/alin-4@2009-04-14"
    assert view.act == "cp"
    assert view.text.startswith("(4) Infracțiuni grave se consideră faptele")
    assert view.valid_from == BASE
    assert view.valid_to is None
    assert view.amended_by is None
    assert view.children == []
    assert view.truncated is False


def test_alineat_gets_the_heading_of_its_article():
    view = get_provision(fixture_store(), "md/cp/art-60/alin-1/lit-c", as_of=TODAY)

    assert view.heading == "Prescripția tragerii la răspundere penală"
    assert view.text == "c) 15 ani de la săvîrșirea unei infracțiuni grave;"


def test_article_lists_its_alineate_in_order():
    view = get_provision(fixture_store(), "md/cp/art-60", as_of=TODAY)

    assert view.heading == "Prescripția tragerii la răspundere penală"
    assert view.text.startswith("Articolul 60. Prescripția tragerii la răspundere penală\n(1)")
    assert view.children == [f"md/cp/art-60/alin-{n}" for n in range(1, 9)]


def test_default_as_of_is_today():
    view = get_provision(fixture_store(), "md/cp/art-326/alin-1")

    assert view.version == "md/cp/art-326/alin-1@2009-04-14"


def test_long_text_is_trimmed():
    full = get_provision(fixture_store(), "md/cp/art-60", as_of=TODAY, max_chars=100_000)
    trimmed = get_provision(fixture_store(), "md/cp/art-60", as_of=TODAY, max_chars=100)

    assert full.truncated is False
    assert trimmed.truncated is True
    assert trimmed.text == full.text[:100]


def test_text_of_exactly_max_chars_is_not_trimmed():
    full = get_provision(fixture_store(), "md/cp/art-16/alin-4", as_of=TODAY)

    view = get_provision(fixture_store(), "md/cp/art-16/alin-4", as_of=TODAY, max_chars=len(full.text))

    assert view.text == full.text
    assert view.truncated is False


def test_repealed_units_are_not_listed_as_children():
    def version(pid: str, text: str) -> ProvisionVersion:
        return ProvisionVersion(provision_id=pid, valid_from=BASE, text=text, content_hash=pid)

    store = small_store(
        version("md/cp/art-326", "Articolul 326. Traficul de influență"),
        version("md/cp/art-326/alin-1", "(1) ..."),
        version("md/cp/art-326/alin-2", ""),
        version("md/cp/art-326/alin-3", "(3) ..."),
    )

    view = get_provision(store, "md/cp/art-326", as_of=TODAY)

    assert view.children == ["md/cp/art-326/alin-1", "md/cp/art-326/alin-3"]


@pytest.mark.parametrize(
    ("provision_id", "as_of", "message"),
    [
        pytest.param("md/cp/art-999", TODAY, "no provision md/cp/art-999 in the corpus", id="unknown"),
        pytest.param(
            "md/cp/art-16", date(2009, 4, 13), "md/cp/art-16 was not in force on 2009-04-13", id="too-early"
        ),
    ],
)
def test_missing_provision(provision_id: str, as_of: date, message: str):
    with pytest.raises(ProvisionNotFound, match=message):
        get_provision(fixture_store(), provision_id, as_of=as_of)


@pytest.mark.parametrize(
    ("provision_id", "max_chars"),
    [
        pytest.param("art. 16 alin. (4)", 2000, id="malformed-id"),
        pytest.param("md/cp/art-16", 0, id="max-chars-zero"),
    ],
)
def test_bad_arguments(provision_id: str, max_chars: int):
    with pytest.raises(ValueError):
        get_provision(fixture_store(), provision_id, as_of=TODAY, max_chars=max_chars)
