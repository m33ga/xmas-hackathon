from coliziune.harness.grounding import ground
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


def test_rag_mode_counts_retrieved_but_keeps_other_well_formed_citations():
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
