from datetime import date

import pytest

from coliziune.tools.fulltext import Match, fold, query_stems
from coliziune.tools.search import search_text
from tests.tools.examples import TODAY, fixture_store


def found(query: str, **kwargs) -> list[str]:
    kwargs.setdefault("as_of", TODAY)
    return [hit.id for hit in search_text(fixture_store(), query, **kwargs)]


def test_heading_words_find_the_article():
    assert found("prescripție")[:2] == ["md/cp/art-60", "md/cp/art-97"]


def test_query_without_diacritics():
    assert found("persoana grav bolnava")[0] == "md/cp/art-95"


def test_old_and_new_spelling_find_the_same_provisions():
    new = found("până", limit=100)

    assert new == found("pînă", limit=100)
    assert "md/cp/art-326/alin-1" in new


def test_hit_has_version_heading_snippet_and_score():
    hits = search_text(fixture_store(), "trafic de influență", as_of=TODAY)

    assert [h.id for h in hits[:2]] == ["md/cp/art-326", "md/cp/art-326/alin-1"]
    alineat = hits[1]
    assert alineat.version == "md/cp/art-326/alin-1@2009-04-14"
    assert alineat.heading == "Traficul de influență"
    assert "influență" in alineat.snippet
    assert alineat.score > 0


def test_best_hits_come_first():
    scores = [hit.score for hit in search_text(fixture_store(), "infracțiuni grave", as_of=TODAY, limit=100)]

    assert scores == sorted(scores, reverse=True)


def test_limit():
    assert len(found("infracțiuni", limit=2)) == 2


def test_act_filter():
    assert found("prescripție", act="cp")
    assert found("prescripție", act="cc") == []


def test_nothing_in_force_before_2009():
    assert found("prescripție", as_of=date(2009, 4, 13)) == []


def test_query_of_stop_words_finds_nothing():
    assert found("care sau din 60") == []


@pytest.mark.parametrize(
    "kwargs",
    [
        pytest.param({"limit": 0}, id="limit-zero"),
        pytest.param({"act": "not an act"}, id="bad-act"),
    ],
)
def test_bad_arguments(kwargs: dict):
    with pytest.raises(ValueError):
        search_text(fixture_store(), "prescripție", as_of=TODAY, **kwargs)


@pytest.mark.parametrize(
    ("word", "folded"),
    [("pînă", "pina"), ("până", "pina"), ("Infracțiunii", "infractiunii"), ("ROMÂNIA", "rominia")],
)
def test_fold_like_ro_fold_and_unaccent(word: str, folded: str):
    assert fold(word) == folded


def test_query_stems_skip_short_and_common_words():
    assert query_stems("Prescripția tragerii la răspundere sau art. 60") == {"prescr", "trager", "raspun"}


def test_more_distinct_words_always_score_higher():
    two_words = Match(words=2, occurrences=2, start=0, end=1)
    one_word_many_times = Match(words=1, occurrences=50, start=0, end=1)

    assert two_words.score > one_word_many_times.score
