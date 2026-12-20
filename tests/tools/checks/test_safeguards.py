import pytest

from coliziune.contracts import ProvisionVersion
from coliziune.tools.checks.safeguards import removed_safeguards, repealed_safeguards
from tests.tools.examples import BASE, fixture_store

ART_326 = "md/cp/art-326/alin-1"


def version(text: str, pid: str = ART_326) -> ProvisionVersion:
    return ProvisionVersion(provision_id=pid, valid_from=BASE, text=text, content_hash="h")


def removed(before: str, after: str) -> list[tuple[str, str]]:
    """(severity, the quoted phrases) of each finding."""
    findings = removed_safeguards(version(before), after)
    return [(f.severity, f.explanation.split("conține ")[1].split(", formulare")[0]) for f in findings]


def test_dropping_intent_from_the_2009_text():
    text = (
        fixture_store().versions[ART_326][0].text
    )  # "... săvîrșite intenționat ... în scopul de a-l face ..."

    [finding] = removed_safeguards(fixture_store().versions[ART_326][0], text.replace("intenționat ", ""))

    assert (finding.kind, finding.severity, finding.target, finding.source) == (
        "removed_safeguard",
        "high",
        ART_326,
        "check",
    )
    assert finding.title == "Se elimină forma vinovăției"
    assert finding.explanation.startswith("Textul nou nu mai conține „intenționat”, formulare care limitează")
    assert finding.citations == [f"{ART_326}@2009-04-14"]


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        pytest.param(
            "percheziția se face cu autorizarea judecătorului de instrucție",
            "percheziția se face cu acordul procurorului",
            [("high", "„autorizarea judecătorului”, „judecătorului de instrucție”")],
            id="judge",
        ),
        pytest.param(
            "se confiscă în baza hotărîrii definitive a instanței de judecată",
            "se confiscă de organul de urmărire penală",
            [("high", "„hotărîrii definitive a instanței”")],
            id="court-decision-old-spelling",
        ),
        pytest.param(
            "persoana are dreptul la apărător",
            "persoana poate fi asistată",
            [("high", "„are dreptul”")],
            id="right",
        ),
        pytest.param(
            "se aplică numai minorilor, cu excepția celor emancipați",
            "se aplică minorilor",
            [("medium", "„numai”, „cu excepția”")],
            id="limits",
        ),
        pytest.param(
            "c) cu primirea de bunuri în proporții mari",
            "c) cu primirea de bunuri",
            [("medium", "„în proporții mari”")],
            id="threshold",
        ),
        pytest.param(
            "c) cu cauzarea de daune în proporții considerabile;",
            "c) cu cauzarea de daune;",
            [("medium", "„în proporții considerabile”")],
            id="considerable-damage",
        ),
        pytest.param(
            "faptele săvîrșite cu intenție și numai în public",
            "faptele săvîrșite",
            [("high", "„cu intenție”"), ("medium", "„numai”")],
            id="two-kinds",
        ),
    ],
)
def test_each_kind_of_safeguard(before: str, after: str, expected: list[tuple[str, str]]):
    assert removed(before, after) == expected


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param("săvîrșite cu intenție", "săvârșite cu intenție", id="new-spelling-only"),
        pytest.param(
            "se pedepsește cu închisoare de pînă la 3 ani",
            "se pedepsește cu închisoare de până la 5 ani",
            id="no-safeguard",
        ),
        pytest.param("faptele săvîrșite", "faptele săvîrșite cu intenție", id="added-not-removed"),
        pytest.param("numai X și numai Y", "numai X și numai Y și Z", id="same-count"),
    ],
)
def test_nothing_removed(before: str, after: str):
    assert removed(before, after) == []


def test_one_of_two_occurrences_removed():
    assert removed("numai X și numai Y", "numai X și Y") == [("medium", "„numai”")]


ART_91_5 = (
    "(5) Persoana care execută pedeapsa detențiunii pe viață poate fi liberată condiționat de pedeapsă "
    "înainte de termen dacă instanța de judecată consideră că nu mai există necesitatea executării de mai "
    "departe a pedepsei în baza unei evaluări care ia în considerare realizarea programului individual de "
    "executare a pedepsei, precum și un risc scăzut de recidivă, care să justifice liberarea înainte de "
    "executarea completă a pedepsei."
)
ART_91_6_3 = (
    "(6³) Prevederile alin. (1), (3), (4) și (6) nu se aplică persoanei condamnate la detențiune pe viață "
    "a cărei pedeapsă a fost comutată în închisoare potrivit actului de amnistie sau grațiere."
)


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        pytest.param(
            ART_91_5,
            ART_91_5.replace(", precum și un risc scăzut de recidivă", ""),
            [("high", "„risc scăzut de recidivă”")],
            id="low-risk-of-reoffending",
        ),
        pytest.param(
            "d) la 30 de ani de închisoare, dacă este condamnată la detenţiune pe viaţă, cu condiţia lipsei "
            "riscului de recidivă, constatată de un expert psiholog judiciar atestat",
            "d) la 30 de ani de închisoare, dacă este condamnată la detenţiune pe viaţă",
            [("high", "„cu condiţia”, „lipsei riscului de recidivă”, „expert psiholog”")],
            id="amnesty-law-2021-art-7-lit-d",
        ),
        pytest.param(
            ART_91_6_3,
            "(6³) Prevederile alin. (1) se aplică și persoanei condamnate la detențiune pe viață.",
            [("high", "„nu se aplică”")],
            id="exclusion",
        ),
    ],
)
def test_exclusions_and_conditions_of_a_benefit(before: str, after: str, expected: list[tuple[str, str]]):
    assert removed(before, after) == expected


def test_a_repealed_exclusion_is_a_removed_safeguard():
    [finding] = repealed_safeguards(version(ART_91_6_3, "md/cp/art-91/alin-6-3"))

    assert (finding.kind, finding.severity, finding.target) == (
        "removed_safeguard",
        "high",
        "md/cp/art-91/alin-6-3",
    )
    assert finding.title == "Se elimină o excludere de la aplicare"
    assert finding.explanation.startswith("Unitatea abrogată conține „nu se aplică”, formulare care exclude")
    assert finding.citations == ["md/cp/art-91/alin-6-3@2009-04-14"]


def test_a_repealed_offence_does_not_remove_its_mental_element():
    """Repealing an offence that needed intent narrows liability: only exclusions and conditions count."""
    assert repealed_safeguards(version("Faptele săvîrșite cu intenție numai în public se pedepsesc")) == []
