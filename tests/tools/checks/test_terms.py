import dataclasses

import pytest

from coliziune.contracts import AmendmentOp, ChangeSet, ProvisionVersion
from coliziune.tools.checks.run import run_checks
from coliziune.tools.checks.terms import provisions_count
from coliziune.tools.definitions import defined_terms, term_stems, uses_term
from coliziune.tools.store import MemoryStore, load_change_sets
from tests.tools.examples import BASE, fixture_store, small_store

MINOR = "md/cp/art-16/alin-2"
"""(2) Infracțiuni ușoare se consideră ...; used by art. 60 alin. (1) lit. a) and art. 97 lit. a)."""


def change_set(*ops: AmendmentOp) -> ChangeSet:
    base = next(r[-1] for r in load_change_sets().values() if r[-1].ops[0].target == "md/cp/art-326/alin-1")
    return base.model_copy(update={"ops": list(ops)})


def checks(*ops: AmendmentOp, store: MemoryStore | None = None) -> list:
    proposal = change_set(*ops)
    store = dataclasses.replace(store or fixture_store(), change_sets={proposal.id: [proposal]})
    return [f for f in run_checks(store, proposal.id) if f.kind == "undefined_term"]


def repeal(target: str) -> AmendmentOp:
    return AmendmentOp(target=target, op="repeal", confidence="rule")


def replace(target: str, text: str) -> AmendmentOp:
    return AmendmentOp(target=target, op="replace", text=text, confidence="rule")


def test_repealing_a_definition_the_law_still_uses():
    [finding] = checks(repeal(MINOR))

    assert (finding.kind, finding.severity, finding.target, finding.source) == (
        "undefined_term",
        "medium",
        MINOR,
        "check",
    )
    assert finding.citations == [
        f"{MINOR}@2009-04-14",
        "md/cp/art-60/alin-1/lit-a@2009-04-14",
        "md/cp/art-97/alin-1/lit-a@2009-04-14",
    ]
    assert finding.explanation == (
        "Modificarea abrogă definiția termenului „Infracțiuni ușoare” din art. 16 alin. (2), iar nicio "
        "altă prevedere în vigoare nu îl definește. Termenul este folosit în continuare în 2 prevederi "
        "în vigoare, de exemplu art. 60 alin. (1) lit. a), art. 97 alin. (1) lit. a)."
    )


def test_rewriting_away_the_definition():
    [finding] = checks(replace(MINOR, "(2) Faptele mărunte se judecă în procedură simplificată."))

    assert finding.explanation.startswith("Modificarea schimbă definiția termenului „Infracțiuni ușoare”")


def test_a_longer_term_does_not_keep_a_shorter_one_defined():
    # alin. (3), (5) and (6) define "infracțiuni mai puțin / deosebit de / excepțional de grave"
    [finding] = checks(repeal("md/cp/art-16/alin-4"))

    assert "„Infracțiuni grave”" in finding.explanation
    assert "md/cp/art-60/alin-1/lit-c@2009-04-14" in finding.citations


@pytest.mark.parametrize(
    "ops",
    [
        pytest.param(
            [
                replace(
                    MINOR,
                    "(2) Infracțiuni ușoare se consideră faptele pedepsite cu închisoare de până la 3 ani.",
                )
            ],
            id="new-text-still-defines-it",
        ),
        pytest.param(
            [
                repeal(MINOR),
                AmendmentOp(
                    target="md/cp/art-16/alin-7",
                    op="insert",
                    text="(7) Infracțiuni ușoare se consideră faptele ...",
                    position={"after": "md/cp/art-16/alin-6"},
                    confidence="rule",
                ),
            ],
            id="defined-again-by-the-change-set",
        ),
        pytest.param([repeal("md/cp/art-16/alin-1")], id="no-definition-in-the-unit"),
    ],
)
def test_terms_that_stay_defined_or_were_not_defined(ops: list[AmendmentOp]):
    assert checks(*ops) == []


def test_an_unused_term_gives_nothing():
    text = "(1) Prin dispozitiv ciudat se înțelege orice obiect ..."
    definition = ProvisionVersion(
        provision_id="md/cp/art-500/alin-1", valid_from=BASE, text=text, content_hash="h"
    )

    assert checks(repeal("md/cp/art-500/alin-1"), store=small_store(definition)) == []


def test_defined_terms_reads_both_forms():
    article_16 = fixture_store().versions["md/cp/art-16"][0].text

    assert defined_terms(article_16) == [
        "Infracțiuni ușoare",
        "Infracțiuni mai puțin grave",
        "Infracțiuni grave",
        "Infracțiuni deosebit de grave",
        "Infracțiuni excepțional de grave",
    ]
    assert defined_terms("(1) Prin persoană publică se înțelege: funcționarul public ...") == [
        "persoană publică"
    ]


def test_uses_term_needs_the_words_in_a_row_in_any_form():
    stems = term_stems("infracțiuni ușoare")

    assert uses_term("2 ani de la săvîrșirea unei infracțiuni ușoare;", stems)
    assert uses_term("în caz de condamnare pentru o infracțiune ușoară;", stems)
    assert not uses_term("infracțiuni grave și fapte ușoare", stems)


@pytest.mark.parametrize(
    ("count", "words"),
    [(1, "o prevedere"), (2, "2 prevederi"), (19, "19 prevederi"), (29, "29 de prevederi")],
)
def test_provisions_count(count: int, words: str):
    assert provisions_count(count) == words
