import dataclasses
from datetime import date

import pytest

from coliziune.contracts import AmendmentOp, ChangeSet, ProvisionVersion
from coliziune.tools.checks.references import broken_references
from coliziune.tools.checks.run import run_checks
from coliziune.tools.store import load_change_sets
from tests.tools.examples import fixture_store

NEW_UNIT = "md/cp/art-326/alin-4"


def broken_reference_fixture() -> ChangeSet:
    """WS2's fixture: a new art. 326 alin. (4) that cites alin. (7) and art. 190², neither of which exists."""
    sets = load_change_sets()
    return next(revisions[-1] for revisions in sets.values() if revisions[-1].ops[0].target == NEW_UNIT)


def insert(target: str, text: str, after: str) -> AmendmentOp:
    return AmendmentOp(target=target, op="insert", text=text, position={"after": after}, confidence="rule")


def with_ops(*ops: AmendmentOp) -> ChangeSet:
    return broken_reference_fixture().model_copy(update={"ops": list(ops)})


def cited(text: str, change_set: ChangeSet | None = None) -> list[str]:
    """The explanations' cited units, for a new art. 326 alin. (4) with this text."""
    change_set = change_set or with_ops(insert(NEW_UNIT, text, "md/cp/art-326/alin-3"))
    findings = broken_references(fixture_store(), change_set, NEW_UNIT, text)
    return [finding.explanation.split("adică la ")[1].split(", ")[0] for finding in findings]


def test_the_fixture_cites_two_units_that_do_not_exist():
    change_set = broken_reference_fixture()
    text = change_set.ops[0].text or ""

    findings = broken_references(fixture_store(), change_set, NEW_UNIT, text)

    assert [(f.kind, f.severity, f.target, f.source) for f in findings] == [
        ("broken_reference", "high", NEW_UNIT, "check"),
        ("broken_reference", "high", NEW_UNIT, "check"),
    ]
    assert "„alin. (7)”, adică la art. 326 alin. (7)" in findings[0].explanation
    assert findings[0].citations == ["md/cp/art-326@2009-04-14"]  # the article it should be in
    assert "„art. 190²”, adică la art. 190^2" in findings[1].explanation
    assert findings[1].citations == ["md/cp/art-326@2009-04-14"]  # nothing around art. 190²: the changed one


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("(4) Acțiunile prevăzute la alin. (1) sau (2) ...", id="units-of-the-same-article"),
        pytest.param("(4) ... în condițiile art.60 și 97 ...", id="list-of-articles"),
        pytest.param("(4) ... conform art. 16 alin. (4) din prezentul cod ...", id="own-code-named"),
        pytest.param("(4) ... conform art. 7 din Codul de procedură penală ...", id="another-code"),
        pytest.param("(4) Fapta se pedepsește cu închisoare de la 5 la 10 ani.", id="no-citation"),
    ],
)
def test_citations_that_hold(text: str):
    assert cited(text) == []


def test_only_the_missing_unit_of_a_list_is_reported():
    assert cited("(4) ... în condițiile art.60 și 999 ...") == ["art. 999"]


def test_a_unit_the_change_set_inserts_exists():
    text = "(4) Acțiunile prevăzute la alin. (5) ..."
    change_set = with_ops(
        insert(NEW_UNIT, text, "md/cp/art-326/alin-3"),
        insert("md/cp/art-326/alin-5", "(5) ...", NEW_UNIT),
    )

    assert cited(text, change_set) == []


def test_units_inside_an_inserted_article_exist():
    text = "Articolul 190¹. ...\n(1) ...\n(2) Faptele prevăzute la alin. (1) ..."
    change_set = with_ops(insert("md/cp/art-190-1", text, "md/cp/art-190"))

    assert broken_references(fixture_store(), change_set, "md/cp/art-190-1", text) == []


def test_a_unit_the_change_set_repeals_is_broken():
    text = "(4) Acțiunile prevăzute la alin. (1) ..."
    change_set = with_ops(
        insert(NEW_UNIT, text, "md/cp/art-326/alin-3"),
        AmendmentOp(target="md/cp/art-326/alin-1", op="repeal", confidence="rule"),
    )

    assert cited(text, change_set) == ["art. 326 alin. (1)"]


def test_a_repealed_article_is_cited_by_its_empty_and_its_last_version():
    text = "(4) Se pedepsesc și acțiunile în sensul art. 125."
    change_set = with_ops(insert(NEW_UNIT, text, "md/cp/art-326/alin-3")).model_copy(
        update={"base_date": date(2026, 12, 20)}
    )
    old = ProvisionVersion(
        provision_id="md/cp/art-125",
        valid_from=date(2009, 4, 14),
        valid_to=date(2019, 1, 12),
        text="Articolul 125. Desfășurarea ilegală a activității de întreprinzător ...",
        content_hash="art-125-old",
    )
    repealed = ProvisionVersion(
        provision_id="md/cp/art-125", valid_from=date(2019, 1, 12), text="", content_hash="art-125-empty"
    )
    store = fixture_store()
    store = dataclasses.replace(store, versions={**store.versions, "md/cp/art-125": [old, repealed]})

    [finding] = broken_references(store, change_set, NEW_UNIT, text)

    assert finding.citations == ["md/cp/art-125@2019-01-12", "md/cp/art-125@2009-04-14"]
    assert "art. 125, prevedere abrogată din 2019-01-12" in finding.explanation
    assert "Ultima redacție cu text este cea din 2009-04-14." in finding.explanation


def test_a_unit_the_change_set_repeals_is_cited_by_the_version_it_removes():
    text = "(4) Acțiunile prevăzute la alin. (1) ..."
    change_set = with_ops(
        insert(NEW_UNIT, text, "md/cp/art-326/alin-3"),
        AmendmentOp(target="md/cp/art-326/alin-1", op="repeal", confidence="rule"),
    )

    [finding] = broken_references(fixture_store(), change_set, NEW_UNIT, text)

    assert finding.citations == ["md/cp/art-326/alin-1@2009-04-14"]
    assert "prevedere pe care modificarea o abrogă" in finding.explanation


def test_run_checks_reports_broken_references_of_inserted_units():
    change_set = broken_reference_fixture()
    store = dataclasses.replace(fixture_store(), change_sets={change_set.id: [change_set]})

    assert [f.kind for f in run_checks(store, change_set.id)] == ["broken_reference", "broken_reference"]
