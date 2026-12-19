from datetime import date

import pytest

from coliziune.contracts import ProvisionVersion
from coliziune.tools.citing import snippet, who_cites
from coliziune.tools.errors import ProvisionNotFound
from coliziune.tools.store import Reference
from coliziune.tools.text import SNIPPET_RADIUS
from tests.tools.examples import BASE, TODAY, fixture_store, small_store


def cited_by(provision_id: str, **kwargs) -> list[tuple[str, str]]:
    return [(hit.from_id, hit.citation) for hit in who_cites(fixture_store(), provision_id, **kwargs)]


def test_alineat_is_cited_directly_and_through_its_article():
    assert cited_by("md/cp/art-60/alin-1", as_of=TODAY) == [
        ("md/cp/art-60/alin-4", "alin.(1)"),
        ("md/cp/art-95/alin-4", "art.60 și 97"),
    ]


def test_article_is_cited_directly_and_through_its_units():
    assert cited_by("md/cp/art-97", as_of=TODAY) == [
        ("md/cp/art-95/alin-4", "art.60 și 97"),
        ("md/cp/art-97/alin-3", "alin.(1) și (2)"),
    ]


def test_one_hit_per_citation_even_when_it_names_two_targets():
    # art. 95 alin. (4) cites alin. (1) and alin. (2) with the same words
    assert cited_by("md/cp/art-95", as_of=TODAY) == [
        ("md/cp/art-95/alin-2", "alin.(1)"),
        ("md/cp/art-95/alin-4", "alin.(1) și (2)"),
    ]


def test_hit_carries_the_version_and_the_text_around_the_citation():
    [_, hit] = who_cites(fixture_store(), "md/cp/art-60/alin-1", as_of=TODAY)

    assert hit.version == "md/cp/art-95/alin-4@2009-04-14"
    assert hit.snippet.endswith("dacă nu au expirat termenele prescripției prevăzute la art.60 și 97.")


def test_provision_nobody_cites():
    assert cited_by("md/cp/art-16", as_of=TODAY) == []


def test_limit():
    assert cited_by("md/cp/art-60/alin-1", as_of=TODAY, limit=1) == [("md/cp/art-60/alin-4", "alin.(1)")]


def test_nothing_cites_before_the_citing_texts_existed():
    assert cited_by("md/cp/art-60/alin-1", as_of=date(2009, 4, 13)) == []


def test_only_the_citing_version_in_force_counts():
    citing = "md/cp/art-95/alin-4"
    old = ProvisionVersion(
        provision_id=citing,
        valid_from=BASE,
        valid_to=date(2012, 1, 1),
        text="... art.60 ...",
        content_hash="a",
    )
    new = ProvisionVersion(provision_id=citing, valid_from=date(2012, 1, 1), text="(4) ...", content_hash="b")
    target = ProvisionVersion(provision_id="md/cp/art-60", valid_from=BASE, text="...", content_hash="c")
    store = small_store(old, new, target)
    store.references.append(Reference(citing, BASE, "md/cp/art-60", "art.60"))

    assert [h.from_id for h in who_cites(store, "md/cp/art-60", as_of=date(2011, 6, 1))] == [citing]
    assert who_cites(store, "md/cp/art-60", as_of=TODAY) == []


def test_missing_provision():
    with pytest.raises(ProvisionNotFound, match="no provision md/cp/art-999 in the corpus"):
        who_cites(fixture_store(), "md/cp/art-999", as_of=TODAY)


def test_new_unit_gets_the_citations_of_the_article_it_goes_into():
    # an insert op targets an alineat the corpus does not have yet
    assert cited_by("md/cp/art-60/alin-9", as_of=TODAY) == [("md/cp/art-95/alin-4", "art.60 și 97")]


def test_new_article_with_nothing_around_it_is_not_found():
    with pytest.raises(ProvisionNotFound, match="no provision md/cp/art-999/alin-1 in the corpus"):
        who_cites(fixture_store(), "md/cp/art-999/alin-1", as_of=TODAY)


def test_limit_must_be_positive():
    with pytest.raises(ValueError):
        who_cites(fixture_store(), "md/cp/art-60", as_of=TODAY, limit=0)


def test_snippet_of_a_long_text_is_cut_on_both_sides():
    text = "a" * 500 + " art.60 " + "b" * 500

    cut = snippet(text, "art.60")

    assert cut.startswith("...a")
    assert cut.endswith("b...")
    assert "art.60" in cut
    assert len(cut) == len("art.60") + 2 * SNIPPET_RADIUS + 2 * len("...")


def test_snippet_without_the_citation_shows_the_start():
    assert snippet("x" * 1000, "art.60").startswith("xxx")
