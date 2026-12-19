from datetime import date

import pytest
from pydantic import ValidationError

from coliziune.contracts import (
    ActSummary,
    ApplyResult,
    ArticleView,
    CitingHit,
    DefinitionHit,
    HistoryEntry,
    ProvisionVersion,
    ProvisionView,
    SearchHit,
)

VIEW = {
    "id": "md/cp/art-326/alin-1",
    "version": "md/cp/art-326/alin-1@2024-01-25",
    "act": "cp",
    "heading": None,
    "text": "(1) Pretinderea, acceptarea sau primirea ...",
    "valid_from": "2024-01-25",
    "valid_to": None,
    "amended_by": "lege-2024-1",
    "children": ["md/cp/art-326/alin-1/lit-a"],
}


def test_provision_view() -> None:
    view = ProvisionView.model_validate(VIEW)
    assert view.truncated is False
    assert view.valid_from == date(2024, 1, 25)


def test_article_view_expands_children() -> None:
    child = {**VIEW, "children": []}
    article = ArticleView.model_validate(
        {**VIEW, "id": "md/cp/art-326", "version": "md/cp/art-326@2024-01-25", "children": [child]}
    )
    assert isinstance(article.children[0], ArticleView)


def test_view_rejects_bad_version() -> None:
    with pytest.raises(ValidationError):
        ProvisionView.model_validate({**VIEW, "version": "md/cp/art-326/alin-1"})


def test_other_tool_outputs() -> None:
    ActSummary(id="cp", kind="code", title="Codul penal", in_force_on=date(2009, 5, 24), provisions=2400)
    CitingHit(
        from_id="md/cp/art-60/alin-1",
        version="md/cp/art-60/alin-1@2009-04-14",
        citation="art.16 alin.(2)",
        snippet="...",
    )
    SearchHit(
        id="md/cp/art-16", version="md/cp/art-16@2009-04-14", heading="Clasificarea", snippet="s", score=0.4
    )
    DefinitionHit(id="md/cp/art-123", version="md/cp/art-123@2009-04-14", snippet="persoană publică")
    HistoryEntry(version="md/cp/art-16@2009-04-14", valid_from=date(2009, 4, 14), text="...")
    ApplyResult(before=None, after="(1¹) ...")


def test_provision_version_id() -> None:
    row = ProvisionVersion(
        provision_id="md/cp/art-326/alin-1", valid_from=date(2024, 1, 25), text="...", content_hash="abc"
    )
    assert row.version_id == "md/cp/art-326/alin-1@2024-01-25"
