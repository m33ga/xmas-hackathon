"""Reference linking within an act."""

from coliziune.corpus.links import citations, link, unit_refs
from coliziune.corpus.parse import Provision


def provision(pid: str, own_text: str = "") -> Provision:
    parent = pid.rsplit("/", 1)[0] if pid.count("/") > 2 else None
    return Provision(pid, parent, 1, None, own_text, own_text)


CORPUS = [
    provision("md/cp/art-16"),
    provision("md/cp/art-16/alin-2"),
    provision("md/cp/art-60"),
    provision("md/cp/art-60/alin-1"),
    provision("md/cp/art-97"),
    provision("md/cp/art-145"),
    provision("md/cp/art-145/alin-2"),
    provision("md/cp/art-145/alin-2/lit-b"),
    provision("md/cp/art-260"),
    provision("md/cp/art-260-1"),
]


def links_of(text: str, at: str = "md/cp/art-95/alin-4"):
    report = link([*CORPUS, provision(at, text)], "cp")
    return [(r.to_provision, r.citation) for r in report.references if r.from_provision == at], report


def test_lists_and_chains() -> None:
    found, _ = links_of("termenele prevăzute la art.60 şi 97 și la art.145 alin.(2) lit.b)")
    assert found == [  # citations are read on normalised text: ş becomes ș
        ("md/cp/art-60", "art.60 și 97"),
        ("md/cp/art-97", "art.60 și 97"),
        ("md/cp/art-145/alin-2/lit-b", "art.145 alin.(2) lit.b)"),
    ]


def test_relative_citation_stays_in_the_article() -> None:
    found, _ = links_of("expirarea termenelor prevăzute la alin.(1)", at="md/cp/art-60/alin-4")
    assert found == [("md/cp/art-60/alin-1", "alin.(1)")]


def test_inner_units_apply_to_the_last_article_of_a_list() -> None:
    found, report = links_of("prevăzute la art.16, 145 alin.(2)")
    assert found == [
        ("md/cp/art-16", "art.16, 145 alin.(2)"),
        ("md/cp/art-145/alin-2", "art.16, 145 alin.(2)"),
    ]
    assert report.unresolved == []


def test_missing_targets_fall_back_to_an_ancestor_or_are_reported() -> None:
    found, report = links_of("art.16 alin.(9) și art.195")
    assert found == [("md/cp/art-16", "art.16 alin.(9)")]
    assert report.unresolved == ["md/cp/art-95/alin-4: art.195 -> md/cp/art-195"]


def test_citations_of_other_acts_are_not_linked() -> None:
    found, report = links_of(
        "în condiţiile art.266 din Codul de procedură penală şi ale art.60 din prezentul cod"
    )
    assert found == [("md/cp/art-60", "art.60")]
    assert report.external == ["md/cp/art-95/alin-4: art.266 (cpp)"]


def test_superscript_ranges_and_grouping() -> None:
    refs = unit_refs("art.260-260³")
    assert [(r.kind, r.values) for r in refs] == [("art", ("260", "260-1", "260-2", "260-3"))]
    chains = citations("art.16 alin.(2), art.60")
    assert [[r.kind for r in chain] for chain in chains] == [["art", "alin"], ["art"]]
    found, _ = links_of("art.260-260¹")
    assert [target for target, _ in found] == ["md/cp/art-260", "md/cp/art-260-1"]
