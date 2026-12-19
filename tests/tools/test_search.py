import unicodedata
from datetime import date

import pytest

from coliziune.tools.fulltext import Match, fold, query_stems, stem
from coliziune.tools.search import search_semantic, search_text
from coliziune.tools.similarity import similarity
from tests.tools.examples import TODAY, fixture_store


def found(query: str, **kwargs) -> list[str]:
    kwargs.setdefault("as_of", TODAY)
    return [hit.id for hit in search_text(fixture_store(), query, **kwargs)]


def similar(query: str, **kwargs) -> list[str]:
    kwargs.setdefault("as_of", TODAY)
    return [hit.id for hit in search_semantic(fixture_store(), query, **kwargs)]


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


def test_decomposed_unicode_query_finds_the_same():
    # "ă" as "a" plus a combining breve, as some clients send it
    decomposed = unicodedata.normalize("NFD", "până la închisoare")

    assert decomposed != "până la închisoare"
    assert found(decomposed, limit=100) == found("până la închisoare", limit=100)
    assert similar(decomposed, limit=5) == similar("până la închisoare", limit=5)
    assert fold(unicodedata.normalize("NFD", "până")) == "pina"


@pytest.mark.parametrize(
    "forms",
    [
        pytest.param(("grav", "gravă", "grave", "gravei"), id="short-adjective"),
        pytest.param(("lege", "legea", "legii", "legile", "legilor"), id="noun"),
        pytest.param(("infracțiune", "infracțiunea", "infracțiunii", "infracțiunilor"), id="long-noun"),
    ],
)
def test_word_forms_share_a_stem(forms: tuple[str, ...]):
    assert len({stem(form) for form in forms}) == 1


def test_other_word_forms_find_the_same_provision():
    assert "md/cp/art-16/alin-4" in found("gravă", limit=100)


def test_query_stems_skip_short_and_common_words():
    assert query_stems("Prescripția tragerii la răspundere sau art. 60") == {"prescr", "trager", "raspun"}


def test_more_distinct_words_always_score_higher():
    two_words = Match(words=2, occurrences=2, start=0, end=1)
    one_word_many_times = Match(words=1, occurrences=50, start=0, end=1)

    assert two_words.score > one_word_many_times.score


def test_semantic_search_finds_other_word_forms_without_diacritics():
    assert similar("persoana bolnava psihic eliberata de pedeapsa")[0] == "md/cp/art-95/alin-1"
    assert similar("clasificarea infractiunilor dupa gravitate")[0].startswith("md/cp/art-16/")


def test_semantic_hits_show_the_start_of_the_provision():
    [hit] = search_semantic(
        fixture_store(), "trafic de influenta asupra unui functionar", as_of=TODAY, limit=1
    )

    assert hit.id == "md/cp/art-326/alin-1"
    assert hit.version == "md/cp/art-326/alin-1@2009-04-14"
    assert hit.heading == "Traficul de influență"
    assert hit.snippet.startswith("(1) Primirea sau extorcarea de bani")
    assert 0 < hit.score <= 1


def test_semantic_ranking_differs_from_full_text():
    query = "trafic de influență"

    assert similar(query, limit=5) != found(query, limit=5)


def test_semantic_search_filters_and_limits():
    assert len(similar("prescripția", limit=3)) == 3
    assert similar("prescripția", act="cc") == []
    assert similar("prescripția", as_of=date(2009, 4, 13)) == []
    assert similar("   ") == []


def test_semantic_search_rejects_bad_arguments():
    with pytest.raises(ValueError):
        search_semantic(fixture_store(), "prescripția", as_of=TODAY, limit=0)


def test_similarity_ignores_case_diacritics_and_spelling():
    assert similarity("PÎNĂ LA", "până la") == pytest.approx(1.0)
    assert similarity("abc", "xyz") == 0.0
