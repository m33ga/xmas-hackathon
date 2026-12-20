import asyncio

from coliziune.contracts import Finding
from coliziune.harness.grounding import ground, guard, merge
from coliziune.harness.output import ModelFinding, ModelReview

GOOD = "md/cp/art-16/alin-3@2009-04-14"
OTHER = "md/cp/art-60/alin-1@2009-04-14"


def finding(target: str = "md/cp/art-324/alin-1", citations: list[str] | None = None) -> ModelFinding:
    return ModelFinding(
        kind="category_change",
        severity="high",
        title="Categoria infracțiunii se schimbă",
        explanation="Pedeapsa maximă scade sub pragul de la art. 16.",
        target=target,
        citations=citations or [],
    )


def test_bare_mode_keeps_well_formed_citations_and_rejects_malformed():
    answer = ModelReview(findings=[finding(citations=[GOOD, "art. 16 Cod penal"])], affected=[])
    result = ground(answer, retrieved=None)
    assert [f.citations for f in result.findings] == [[GOOD]]
    assert result.findings[0].source == "model"
    assert (result.grounding.cited, result.grounding.rejected, result.grounding.dropped) == (2, 1, 0)


def test_finding_with_invalid_target_is_dropped():
    result = ground(ModelReview(findings=[finding(target="articolul 324")]))
    assert result.findings == []
    assert result.grounding.dropped == 1


def test_harness_mode_rejects_citations_not_retrieved_and_drops_uncited_findings():
    answer = ModelReview(findings=[finding(citations=[GOOD, OTHER]), finding(citations=[OTHER])])
    result = ground(answer, retrieved={GOOD}, enforce=True)
    assert len(result.findings) == 1
    assert result.findings[0].citations == [GOOD]
    assert result.grounding.model_dump() == {"retrieved": 1, "cited": 3, "rejected": 2, "dropped": 1}


def test_without_enforce_retrieved_is_counted_but_other_well_formed_citations_are_kept():
    answer = ModelReview(findings=[finding(citations=[GOOD, OTHER])])
    result = ground(answer, retrieved={GOOD})
    assert result.findings[0].citations == [GOOD, OTHER]
    assert result.grounding.model_dump() == {"retrieved": 1, "cited": 2, "rejected": 0, "dropped": 0}


def test_affected_keeps_valid_ids_once():
    answer = ModelReview(affected=["md/cp/art-16/alin-3", "md/cp/art-16/alin-3", "art. 60"])
    assert ground(answer).affected == ["md/cp/art-16/alin-3"]


def test_a_version_id_where_a_provision_id_belongs_names_its_provision():
    answer = ModelReview(
        findings=[finding(target="md/cp/art-324/alin-1@2026-12-19", citations=[GOOD])],
        affected=["md/cp/art-16/alin-3@2009-04-14", "md/cp/art-16/alin-3"],
    )
    result = ground(answer)
    assert [f.target for f in result.findings] == ["md/cp/art-324/alin-1"]
    assert result.affected == ["md/cp/art-16/alin-3"]
    assert result.grounding.dropped == 0


def test_a_retrieved_provision_cited_with_another_date_resolves_to_its_retrieved_version():
    newer = "md/cp/art-326/alin-1@2019-01-12"
    retrieved = {"md/cp/art-326/alin-1@2009-04-14", newer, GOOD}
    answer = ModelReview(findings=[finding(citations=["md/cp/art-326/alin-1@2026-12-20", GOOD])])

    result = ground(answer, retrieved, enforce=True)

    assert result.findings[0].citations == [newer, GOOD]
    assert (result.grounding.rejected, result.unresolved) == (1, 0)  # counted as written, but kept


def test_a_date_before_every_retrieved_version_does_not_resolve():
    answer = ModelReview(findings=[finding(citations=["md/cp/art-16/alin-3@2000-01-01"])])

    result = ground(answer, {GOOD}, enforce=True)

    assert result.findings == []
    assert (result.grounding.rejected, result.grounding.dropped, result.unresolved) == (1, 1, 1)


def test_guard_repairs_once_and_keeps_findings_already_grounded():
    first = ModelReview(
        findings=[finding(citations=[GOOD]), finding(target="md/cp/art-60/alin-1", citations=["invented"])]
    )
    repaired = ModelReview(findings=[finding(target="md/cp/art-60/alin-1", citations=[OTHER])])
    asked: list[int] = []

    async def repair(unresolved: int) -> ModelReview:
        asked.append(unresolved)
        return repaired

    result = asyncio.run(guard(first, {GOOD, OTHER}, repair))

    assert asked == [1]
    assert [(f.target, f.citations) for f in result.findings] == [
        ("md/cp/art-60/alin-1", [OTHER]),
        ("md/cp/art-324/alin-1", [GOOD]),
    ]
    assert result.grounding.model_dump() == {"retrieved": 2, "cited": 2, "rejected": 1, "dropped": 0}


def test_guard_does_not_repair_when_every_citation_resolves():
    async def repair(unresolved: int) -> ModelReview:
        raise AssertionError("no repair expected")

    result = asyncio.run(guard(ModelReview(findings=[finding(citations=[GOOD])]), {GOOD}, repair))

    assert result.findings[0].citations == [GOOD]


def check(citations: list[str], explanation: str = "Fapt stabilit de regulă.") -> Finding:
    return Finding(
        kind="category_change",
        severity="high",
        title="Infracțiunea devine mai puțin gravă",
        explanation=explanation,
        target="md/cp/art-324/alin-1",
        citations=citations,
        source="check",
    )


def test_merge_keeps_the_richer_finding_with_the_citations_of_both():
    model = ground(ModelReview(findings=[finding(citations=[GOOD])])).findings
    rule = check([GOOD, OTHER, "md/cp/art-324/alin-1@2009-04-14"])

    [merged] = merge([rule], model)

    assert merged.source == "check"
    assert merged.citations == [GOOD, OTHER, "md/cp/art-324/alin-1@2009-04-14"]


def test_merge_prefers_the_model_when_it_cites_more():
    model = ground(ModelReview(findings=[finding(citations=[GOOD, OTHER])])).findings
    rule = check(["md/cp/art-324/alin-1@2009-04-14"])

    [merged] = merge([rule], model)

    assert merged.source == "model"
    assert merged.citations == [GOOD, OTHER, "md/cp/art-324/alin-1@2009-04-14"]


def test_findings_of_other_kinds_or_targets_are_not_merged():
    model = ground(ModelReview(findings=[finding(target="md/cp/art-60/alin-1", citations=[GOOD])])).findings

    assert len(merge([check([OTHER])], model)) == 2


def test_merge_prefers_the_check_when_both_cite_as_much():
    model = ground(ModelReview(findings=[finding(citations=[GOOD])]), {GOOD}, enforce=True).findings
    model = [model[0].model_copy(update={"explanation": "O explicație mult mai lungă a modelului. " * 5})]

    [merged] = merge(model, [check([OTHER])])

    assert merged.source == "check"
    assert merged.citations == [OTHER, GOOD]
