import pytest

from coliziune.contracts import ProvisionVersion
from coliziune.tools.definitions import get_definitions
from tests.tools.examples import BASE, TODAY, fixture_store, small_store


def defined_in(term: str, **kwargs: object) -> list[str]:
    kwargs.setdefault("as_of", TODAY)
    return [hit.id for hit in get_definitions(fixture_store(), term, **kwargs)]  # type: ignore[arg-type]


def test_a_term_defined_with_se_considera():
    [hit] = get_definitions(fixture_store(), "infracțiuni ușoare", as_of=TODAY)

    assert hit.id == "md/cp/art-16/alin-2"  # the alineat, not the whole article
    assert hit.version == "md/cp/art-16/alin-2@2009-04-14"
    assert "Infracțiuni ușoare se consideră" in hit.snippet


def test_the_closest_term_comes_first():
    # "mai puțin grave", "deosebit de grave" and "excepțional de grave" also contain both words
    assert defined_in("infracțiuni grave") == [
        "md/cp/art-16/alin-4",
        "md/cp/art-16/alin-3",
        "md/cp/art-16/alin-5",
        "md/cp/art-16/alin-6",
    ]


@pytest.mark.parametrize("term", ["infractiuni usoare", "INFRACȚIUNILE UȘOARE", "infracțiunii ușoare"])
def test_other_forms_and_no_diacritics(term: str):
    assert defined_in(term) == ["md/cp/art-16/alin-2"]


def test_a_term_defined_with_prin_se_intelege():
    text = "(1) Prin persoană publică se înțelege: funcționarul public ..."
    version = ProvisionVersion(
        provision_id="md/cp/art-123/alin-2", valid_from=BASE, text=text, content_hash="h"
    )

    [hit] = get_definitions(small_store(version), "persoanei publice", as_of=TODAY)

    assert hit.id == "md/cp/art-123/alin-2"
    assert hit.snippet.startswith("(1) Prin persoană publică se înțelege")


def test_nothing_defines_an_unknown_term():
    assert defined_in("pisică") == []
    assert defined_in("  ") == []


def test_filters_and_limit():
    assert defined_in("infracțiuni grave", limit=1) == ["md/cp/art-16/alin-4"]
    assert defined_in("infracțiuni ușoare", act="cc") == []
    with pytest.raises(ValueError):
        get_definitions(fixture_store(), "infracțiuni", limit=0)
