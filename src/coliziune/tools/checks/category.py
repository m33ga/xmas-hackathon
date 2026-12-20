"""Offence category (Criminal Code art. 16) and limitation period (art. 60 alin. (1)) checks.

Both checks compare the maximum penalty of a provision before and after a change. The thresholds are
those of the 2009 republication (MO 72-74/2009, art. 195), unchanged in the 2016 consolidated text;
update them when art. 16 or art. 60 alin. (1) is amended.
Each finding cites the changed provision and the exact units that set the category or the period: the
alineate of art. 16 and the letters of art. 60 alin. (1) for the old and the new category, as in force on
the change set's base date.
Finding titles and explanations are in Romanian: members of Parliament read them.
"""

from collections.abc import Mapping
from typing import Literal

from coliziune.contracts import Finding, ProvisionId, ProvisionVersion, Severity, Unit
from coliziune.tools.checks.penalty import Penalty, max_penalty

Category = Literal["minor", "less_serious", "serious", "especially_serious", "exceptionally_serious"]

CATEGORY_ORDER: tuple[Category, ...] = (
    "minor",
    "less_serious",
    "serious",
    "especially_serious",
    "exceptionally_serious",
)
"""From the least to the most serious."""

MINOR_MAX_MONTHS = 2 * 12
"""Art. 16 alin. (2): prison of at most 2 years."""
LESS_SERIOUS_MAX_MONTHS = 5 * 12
"""Art. 16 alin. (3): prison of at most 5 years."""
SERIOUS_MAX_MONTHS = 12 * 12
"""Art. 16 alin. (4): prison of at most 12 years. Above it, art. 16 alin. (5)."""

LIMITATION_YEARS: dict[Category, int] = {
    "minor": 2,
    "less_serious": 5,
    "serious": 15,
    "especially_serious": 20,
    "exceptionally_serious": 25,
}
"""Art. 60 alin. (1): years after which criminal liability lapses, by category."""

CATEGORY_LABELS: dict[Category, str] = {
    "minor": "ușoară",
    "less_serious": "mai puțin gravă",
    "serious": "gravă",
    "especially_serious": "deosebit de gravă",
    "exceptionally_serious": "excepțional de gravă",
}
"""Category names as art. 16 writes them, for finding texts."""

CATEGORY_UNITS: dict[Category, str] = {
    "minor": "alin-2",
    "less_serious": "alin-3",
    "serious": "alin-4",
    "especially_serious": "alin-5",
    "exceptionally_serious": "alin-6",
}
"""The alineat of art. 16 that defines each category."""

LIMITATION_UNITS: dict[Category, str] = {
    "minor": "alin-1/lit-a",
    "less_serious": "alin-1/lit-b",
    "serious": "alin-1/lit-c",
    "especially_serious": "alin-1/lit-d",
    "exceptionally_serious": "alin-1/lit-e",
}
"""The unit of art. 60 that sets each category's limitation period."""

CRIMINAL_CODE = "cp"

Basis = Mapping[Category, ProvisionVersion]
"""For each category, the version in force of the unit that defines it (art. 16) or sets its period
(art. 60); the whole article stands in for a unit the corpus does not have."""


def offence_category(penalty: Penalty) -> Category:
    """The art. 16 category of an offence with this maximum penalty."""
    if penalty.life:
        return "exceptionally_serious"
    months = penalty.max_prison_months
    if months is None or months <= MINOR_MAX_MONTHS:
        return "minor"
    if months <= LESS_SERIOUS_MAX_MONTHS:
        return "less_serious"
    if months <= SERIOUS_MAX_MONTHS:
        return "serious"
    return "especially_serious"


def category_change(before: ProvisionVersion, after_text: str, art16: Basis) -> Finding | None:
    """A finding when the change moves the offence in `before` to another art. 16 category, else None."""
    _require_article(art16, "16")
    penalties = _penalties(before, after_text)
    if penalties is None:
        return None
    old, new = penalties
    old_category, new_category = offence_category(old), offence_category(new)
    if old_category == new_category:
        return None

    less_serious = _rank(new_category) < _rank(old_category)
    return Finding(
        kind="category_change",
        severity=_severity(less_serious),
        title="Infracțiunea devine mai puțin gravă" if less_serious else "Infracțiunea devine mai gravă",
        explanation=(
            f"Pedeapsa maximă se schimbă de la {_describe(old)} la {_describe(new)}. "
            f"Conform art. 16, infracțiunea trece din categoria „{CATEGORY_LABELS[old_category]}” "
            f"în categoria „{CATEGORY_LABELS[new_category]}”."
        ),
        target=before.provision_id,
        citations=_cite(before, art16[old_category], art16[new_category]),
        source="check",
    )


def limitation_change(before: ProvisionVersion, after_text: str, art60: Basis) -> Finding | None:
    """A finding when the change alters the art. 60 limitation period of the offence, else None."""
    _require_article(art60, "60")
    penalties = _penalties(before, after_text)
    if penalties is None:
        return None
    old_category, new_category = (offence_category(penalty) for penalty in penalties)
    old_years, new_years = LIMITATION_YEARS[old_category], LIMITATION_YEARS[new_category]
    if old_years == new_years:
        return None

    shorter = new_years < old_years
    return Finding(
        kind="limitation_change",
        severity=_severity(shorter),
        title="Termenul de prescripție se scurtează" if shorter else "Termenul de prescripție se prelungește",
        explanation=(
            f"Infracțiunea trece din categoria „{CATEGORY_LABELS[old_category]}” în categoria "
            f"„{CATEGORY_LABELS[new_category]}”, așa că termenul de prescripție a tragerii la răspundere "
            f"penală (art. 60 alin. (1)) se schimbă de la {_years(old_years)} la {_years(new_years)}."
        ),
        target=before.provision_id,
        citations=_cite(before, art60[old_category], art60[new_category]),
        source="check",
    )


def _penalties(before: ProvisionVersion, after_text: str) -> tuple[Penalty, Penalty] | None:
    """The maximum penalty before and after, or None when either side has no sanction we can read."""
    if ProvisionId.parse(before.provision_id).act != CRIMINAL_CODE:
        return None
    old, new = max_penalty(before.text), max_penalty(after_text)
    if old is None or new is None:
        return None
    return old, new


def _require_article(basis: Basis, article: str) -> None:
    if set(basis) != set(CATEGORY_ORDER):
        raise ValueError(f"art. {article} basis needs every category, got {sorted(basis)}")
    for version in basis.values():
        pid = ProvisionId.parse(version.provision_id)
        if pid.act != CRIMINAL_CODE or pid.units[0] != Unit("art", article):
            raise ValueError(f"expected a version of Criminal Code art. {article}, got {version.version_id}")


def _cite(*versions: ProvisionVersion) -> list[str]:
    return list(dict.fromkeys(version.version_id for version in versions))


def _rank(category: Category) -> int:
    return CATEGORY_ORDER.index(category)


def _severity(milder: bool) -> Severity:
    """A milder law reaches pending cases too, so it weighs more than a harsher one."""
    return "high" if milder else "medium"


def _describe(penalty: Penalty) -> str:
    """The maximum penalty in Romanian, for example "închisoare de până la 6 ani"."""
    if penalty.life:
        return "detențiune pe viață"
    months = penalty.max_prison_months
    if months is None:
        return "o pedeapsă fără închisoare"
    if months % 12 == 0:
        return f"închisoare de până la {_years(months // 12)}"
    return f"închisoare de până la {months} {'lună' if months == 1 else 'luni'}"


def _years(count: int) -> str:
    """`1 an`, `5 ani`, `20 de ani`: Romanian adds "de" after numbers ending in 20 to 99 or 00."""
    if count == 1:
        return "1 an"
    rest = count % 100
    return f"{count} de ani" if rest == 0 or rest >= 20 else f"{count} ani"
