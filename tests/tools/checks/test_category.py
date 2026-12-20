import json
from datetime import date
from pathlib import Path

import pytest

from coliziune.contracts import ProvisionVersion
from coliziune.tools.checks.category import (
    CATEGORY_ORDER,
    CATEGORY_UNITS,
    LIMITATION_UNITS,
    LIMITATION_YEARS,
    category_change,
    limitation_change,
    offence_category,
)
from coliziune.tools.checks.penalty import Penalty

FIXTURES = Path(__file__).parents[2] / "fixtures"
BASE = date(2009, 4, 14)


def unit(provision_id: str) -> ProvisionVersion:
    return ProvisionVersion(provision_id=provision_id, valid_from=BASE, text="...", content_hash=provision_id)


ART_16 = {category: unit(f"md/cp/art-16/{alin}") for category, alin in CATEGORY_UNITS.items()}
"""Art. 16: the alineat that defines each category."""
ART_60 = {category: unit(f"md/cp/art-60/{lit}") for category, lit in LIMITATION_UNITS.items()}
"""Art. 60 alin. (1): the letter that sets each category's limitation period."""


def cp_326(text: str) -> ProvisionVersion:
    return ProvisionVersion(
        provision_id="md/cp/art-326/alin-1", valid_from=BASE, text=text, content_hash="art-326-1"
    )


def penalty_cut() -> tuple[ProvisionVersion, str]:
    """The art. 326 alin. (1) fixture: the change set cuts the maximum prison term from 6 to 5 years."""
    path = FIXTURES / "changesets" / "manual-cp-326-penalty-cut.json"
    after = json.loads(path.read_text(encoding="utf-8"))["ops"][0]["text"]
    before = after.replace("de până la 5 ani", "de până la 6 ani")
    assert before != after
    return cp_326(before), after


def sanction(prison: str) -> str:
    return f"(1) Fapta se pedepsește cu {prison}."


@pytest.mark.parametrize(
    ("penalty", "category"),
    [
        (Penalty(max_prison_months=None), "minor"),
        (Penalty(max_prison_months=6), "minor"),
        (Penalty(max_prison_months=24), "minor"),
        (Penalty(max_prison_months=30), "less_serious"),
        (Penalty(max_prison_months=60), "less_serious"),
        (Penalty(max_prison_months=72), "serious"),
        (Penalty(max_prison_months=144), "serious"),
        (Penalty(max_prison_months=156), "especially_serious"),
        (Penalty(max_prison_months=240, life=True), "exceptionally_serious"),
    ],
)
def test_offence_category_limits(penalty: Penalty, category: str):
    assert offence_category(penalty) == category


def test_every_category_has_a_limitation_period():
    assert set(LIMITATION_YEARS) == set(CATEGORY_ORDER)
    periods = [LIMITATION_YEARS[category] for category in CATEGORY_ORDER]
    assert periods == sorted(periods)


def test_art_326_penalty_cut_changes_category():
    before, after = penalty_cut()

    finding = category_change(before, after, ART_16)

    assert finding is not None
    assert finding.kind == "category_change"
    assert finding.severity == "high"
    assert finding.source == "check"
    assert finding.target == "md/cp/art-326/alin-1"
    assert finding.citations == [
        before.version_id,
        "md/cp/art-16/alin-4@2009-04-14",  # "grave", before
        "md/cp/art-16/alin-3@2009-04-14",  # "mai puțin grave", after
    ]
    assert finding.title == "Infracțiunea devine mai puțin gravă"
    assert "de la închisoare de până la 6 ani la închisoare de până la 5 ani" in finding.explanation
    assert "din categoria „gravă” în categoria „mai puțin gravă”" in finding.explanation


def test_art_326_penalty_cut_shortens_limitation_period():
    before, after = penalty_cut()

    finding = limitation_change(before, after, ART_60)

    assert finding is not None
    assert finding.kind == "limitation_change"
    assert finding.severity == "high"
    assert finding.citations == [
        before.version_id,
        "md/cp/art-60/alin-1/lit-c@2009-04-14",  # 15 years, before
        "md/cp/art-60/alin-1/lit-b@2009-04-14",  # 5 years, after
    ]
    assert finding.title == "Termenul de prescripție se scurtează"
    assert "se schimbă de la 15 ani la 5 ani" in finding.explanation


def test_harsher_penalty_is_medium():
    before = cp_326(sanction("închisoare de până la 5 ani"))
    after = sanction("închisoare de la 3 la 7 ani")

    category = category_change(before, after, ART_16)
    limitation = limitation_change(before, after, ART_60)

    assert category is not None
    assert category.severity == "medium"
    assert category.title == "Infracțiunea devine mai gravă"
    assert limitation is not None
    assert limitation.severity == "medium"
    assert limitation.title == "Termenul de prescripție se prelungește"


def test_life_imprisonment_texts():
    before = cp_326(sanction("închisoare de la 16 la 20 de ani"))
    after = sanction("închisoare de la 16 la 20 de ani sau cu detențiune pe viață")

    category = category_change(before, after, ART_16)
    limitation = limitation_change(before, after, ART_60)

    assert category is not None
    assert "de la închisoare de până la 20 de ani la detențiune pe viață" in category.explanation
    assert "„deosebit de gravă” în categoria „excepțional de gravă”" in category.explanation
    assert limitation is not None
    assert "de la 20 de ani la 25 de ani" in limitation.explanation


def test_same_category_gives_nothing():
    before = cp_326(sanction("închisoare de până la 6 ani"))
    after = sanction("închisoare de până la 7 ani")

    assert category_change(before, after, ART_16) is None
    assert limitation_change(before, after, ART_60) is None


@pytest.mark.parametrize(
    "after",
    [
        pytest.param("", id="repealed"),
        pytest.param("(1) Fapta se pedepsește cu închisoare pe termen nedeterminat.", id="unreadable"),
    ],
)
def test_unreadable_after_text_gives_nothing(after: str):
    before = cp_326(sanction("închisoare de până la 6 ani"))

    assert category_change(before, after, ART_16) is None
    assert limitation_change(before, after, ART_60) is None


def test_other_codes_are_skipped():
    before = ProvisionVersion(
        provision_id="md/cc/art-69/alin-1",
        valid_from=BASE,
        text=sanction("închisoare de până la 6 ani"),
        content_hash="cc-69-1",
    )

    assert category_change(before, sanction("închisoare de până la 1 an"), ART_16) is None


def test_wrong_article_is_rejected():
    before, after = penalty_cut()

    with pytest.raises(ValueError, match=r"art\. 16"):
        category_change(before, after, ART_60)
    with pytest.raises(ValueError, match=r"art\. 60"):
        limitation_change(before, after, ART_16)


def test_a_basis_without_every_category_is_rejected():
    before, after = penalty_cut()
    partial = {category: version for category, version in ART_16.items() if category != "minor"}

    with pytest.raises(ValueError, match="every category"):
        category_change(before, after, partial)
