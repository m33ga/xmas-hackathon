import uuid
from datetime import UTC, datetime

import pytest

from coliziune.bench.build import change_set_for
from coliziune.bench.scoring import score, targets_match
from coliziune.contracts import (
    AmendmentOp,
    Expected,
    ExpectedFinding,
    Finding,
    GoldenCase,
    Grounding,
    ReviewResult,
    Usage,
    risk_score,
)

TARGET = "md/cp/art-189/alin-2"
REAL = "md/cp/art-16/alin-3@2009-04-14"
CHANGE_SET = change_set_for("case", "Proiect", [AmendmentOp(target=TARGET, op="repeal", confidence="rule")])


def case(*findings: tuple[str, str], affected: list[str] | None = None) -> GoldenCase:
    return GoldenCase(
        id="case",
        task="broken_reference",
        change_set=CHANGE_SET,
        expected=Expected(
            findings=[ExpectedFinding(kind=k, target=t) for k, t in findings], affected=affected or []
        ),
        derived_from="test",
    )


def finding(kind: str, target: str = TARGET, citations: list[str] | None = None, source="model") -> Finding:
    return Finding(
        kind=kind,
        severity="high",
        title="t",
        explanation="e",
        target=target,
        citations=citations or [],
        source=source,
    )


def result(*findings: Finding, cited: int | None = None, rejected: int = 0, affected=None) -> ReviewResult:
    written = sum(len(f.citations) for f in findings if f.source == "model")
    return ReviewResult(
        review_id=uuid.uuid4(),
        change_set_id=CHANGE_SET.id,
        revision=1,
        model="m",
        mode="bare",
        findings=list(findings),
        affected=affected or [],
        risk_score=risk_score(findings),
        grounding=Grounding(
            retrieved=0, cited=written + rejected if cited is None else cited, rejected=rejected, dropped=0
        ),
        usage=Usage(tokens_in=1, tokens_out=1, tool_calls=0, seconds=1.0),
        hardware="test",
        finished_at=datetime.now(UTC),
    )


def real(version: str) -> bool:
    return version == REAL


def test_targets_match_the_provision_and_units_around_or_inside_it():
    assert targets_match(TARGET, TARGET)
    assert targets_match("md/cp/art-189", TARGET)
    assert targets_match(TARGET + "/lit-b", TARGET)
    assert not targets_match("md/cp/art-189/alin-1", TARGET)
    assert not targets_match("md/cp/art-18", "md/cp/art-189")


def test_right_kind_on_the_right_target_is_a_true_positive():
    s = score(case(("broken_reference", TARGET)), result(finding("broken_reference", "md/cp/art-189")), real)
    assert (s.true_positives, s.false_positives, s.false_negatives) == (1, 0, 0)
    assert s.recall == s.precision == 1.0
    assert s.false_alarm is None


def test_wrong_kind_or_target_is_a_miss_and_a_false_positive():
    s = score(
        case(("category_change", TARGET), ("limitation_change", TARGET)),
        result(finding("category_change", "md/cp/art-190"), finding("limitation_change")),
        real,
    )
    assert (s.true_positives, s.false_positives, s.false_negatives) == (1, 1, 1)
    assert s.recall == 0.5 and s.precision == 0.5


def test_unchecked_kinds_and_repeats_are_not_counted():
    s = score(
        case(("broken_reference", TARGET)),
        result(
            finding("broken_reference"),
            finding("broken_reference"),
            finding("affected_provision", "md/cp/art-1"),
        ),
        real,
    )
    assert (s.true_positives, s.false_positives) == (1, 0)


def test_a_finding_of_the_case_kind_on_a_clean_case_is_a_false_alarm():
    assert score(case(), result(finding("conflict")), real).false_alarm is False
    s = score(case(), result(finding("broken_reference")), real)
    assert s.false_alarm is True and s.false_positives == 1
    assert (s.recall, s.precision) == (1.0, 0.0)
    assert (score(case(), result(), real).recall, score(case(), result(), real).precision) == (1.0, 1.0)


def test_every_rule_labelled_kind_is_scored_on_every_finding_case():
    # The generators label the three rule kinds completely: a category change reported on a broken
    # reference case is wrong, so naming one kind everywhere cannot score.
    s = score(case(("broken_reference", TARGET)), result(finding("category_change")), real)
    assert (s.true_positives, s.false_positives, s.false_negatives) == (0, 1, 1)
    assert score(case(), result(finding("category_change")), real).false_alarm is True


def test_kinds_no_case_labels_are_neither_right_nor_wrong():
    s = score(case(("broken_reference", TARGET)), result(finding("undefined_term")), real)
    assert (s.true_positives, s.false_positives, s.false_negatives) == (0, 0, 1)
    assert score(case(), result(finding("conflict")), real).false_alarm is False


def test_without_a_corpus_the_invalid_citations_are_the_guard_rejections():
    s = score(case(), result(finding("other", citations=["md/cp/art-999@2009-04-14"]), rejected=2))
    assert s.invalid_citations == 2 and s.delivered_invalid == 0


def test_a_review_of_another_change_set_is_refused():
    other = result().model_copy(update={"change_set_id": "manual-00000000-0000-4000-8000-000000000000"})
    with pytest.raises(ValueError, match="different change set"):
        score(case(), other, real)


def test_citations_not_in_the_corpus_and_guard_rejections_are_invalid():
    s = score(
        case(("broken_reference", TARGET)),
        result(finding("broken_reference", citations=[REAL, "md/cp/art-999@2009-04-14"]), rejected=2),
        real,
    )
    assert s.citations == 4
    assert s.delivered_citations == 2
    assert s.delivered_invalid == 1
    assert s.invalid_citations == 3


def test_check_findings_are_not_the_models_citations():
    s = score(case(), result(finding("other", citations=["md/cp/art-999@2009-04-14"], source="check")), real)
    assert s.delivered_invalid == 0 and s.invalid_citations == 0


def test_affected_provisions_are_scored_when_the_case_lists_them():
    s = score(
        case(("broken_reference", TARGET), affected=["md/cp/art-21/alin-2", "md/cp/art-190/alin-1"]),
        result(affected=["md/cp/art-21/alin-2", "md/cp/art-5"]),
        real,
    )
    assert s.affected_recall == 0.5 and s.affected_precision == 0.5


def test_a_failed_review_misses_everything():
    s = score(case(("broken_reference", TARGET), affected=["md/cp/art-5"]), None, real)
    assert (s.recall, s.false_negatives, s.affected_recall) == (0.0, 1, 0.0)
    assert score(case(), None, real).false_alarm is False
