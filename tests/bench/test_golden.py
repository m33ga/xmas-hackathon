from pathlib import Path

import pytest

from coliziune.bench.build import build_main, category_of, prison_term
from coliziune.bench.corpus import CorpusTables
from coliziune.bench.golden import load_golden, split_of, write_golden
from coliziune.contracts import GoldenCase

MAIN, SMOKE = Path("bench/golden/main.jsonl"), Path("bench/golden/smoke.jsonl")
CORPUS, FIXTURE = Path("bench/corpus/cp.sql"), Path("tests/fixtures/corpus/cp-sample.sql")
BROKEN = Path("tests/fixtures/changesets/manual-cp-broken-reference.json")


def test_split_is_fixed_by_the_case_id():
    assert split_of("cp-repeal-cited-art-97") == split_of("cp-repeal-cited-art-97")
    ids = [f"case-{n}" for n in range(2000)]
    dev = sum(split_of(i) == "dev" for i in ids) / len(ids)
    assert 0.15 < dev < 0.25


@pytest.mark.parametrize("golden", [MAIN])
def test_committed_split_matches_the_rule(golden):
    rows = dict(
        line.split("\t")
        for line in golden.with_suffix(".split.tsv").read_text(encoding="utf-8").split("\n")
        if line
    )
    cases = load_golden(golden)
    assert rows == {case.id: split_of(case.id) for case in cases}


def test_main_set_is_what_the_builder_makes_from_the_committed_corpus():
    corpus = CorpusTables(CORPUS)
    cases = load_golden(MAIN)
    assert cases == build_main(corpus)
    clean = [c for c in cases if not c.expected.findings]
    assert len(cases) == 70 and len(clean) == 22
    for case in cases:
        op = case.change_set.ops[0]
        assert corpus.exists(op.target), case.id
        for finding in case.expected.findings:
            assert finding.target == op.target


def test_golden_files_round_trip(tmp_path):
    cases = load_golden(MAIN)
    write_golden(tmp_path / "copy.jsonl", cases)
    assert (tmp_path / "copy.jsonl").read_bytes() == MAIN.read_bytes()


def test_repeated_ids_are_refused(tmp_path):
    line = SMOKE.read_text(encoding="utf-8").splitlines()[0]
    (tmp_path / "twice.jsonl").write_text(f"{line}\n{line}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="twice"):
        load_golden(tmp_path / "twice.jsonl")


@pytest.mark.parametrize(
    ("text", "low", "high"),
    [
        ("(1) Furtul\nse pedepsește cu amendă sau cu închisoare de pînă la 2 ani.", None, 2),
        ("(2) Șantajul\nse pedepsește cu închisoare de la 3 la 7 ani cu amendă.", 3, 7),
        ("(3) X\nse pedepsesc cu închisoare de la 6 luni la 3 ani.", 0, 3),
        ("(4) Y\nse pedepsește cu închisoare de la 16 la 20 de ani.", 16, 20),
    ],
)
def test_prison_term_reads_simple_sanctions(text, low, high):
    term = prison_term(text)
    assert term is not None and (term.low, term.high) == (low, high)


@pytest.mark.parametrize(
    "text",
    [
        "(1) Fără sancțiune.",
        "(1) X\nse pedepsește cu închisoare de la 15 la 20 de ani sau cu detențiune pe viață.",
        "(1) X\nse pedepsește cu închisoare de pînă la 2 ani sau cu închisoare de pînă la 3 ani.",
        "(1) X\nse pedepsește cu amendă în mărime de pînă la 300 unități convenționale.",
    ],
)
def test_prison_term_skips_what_it_cannot_read(text):
    assert prison_term(text) is None


def test_categories_follow_art_16():
    assert [category_of(y) for y in (1, 2, 3, 5, 6, 12, 13)] == [
        "minor",
        "minor",
        "less_serious",
        "less_serious",
        "serious",
        "serious",
        "especially_serious",
    ]


def test_case_is_a_contract_model():
    assert isinstance(load_golden(SMOKE)[0], GoldenCase)


def test_the_subset_is_fixed_by_the_id_hash_and_keeps_clean_cases():
    from coliziune.bench.golden import select, subset

    cases = select(load_golden(MAIN), "test")
    picked = subset(cases, 2, 1)
    assert len(picked) == 3
    assert sum(1 for c in picked if not c.expected.findings) == 1
    assert picked == subset(list(reversed(cases)), 2, 1)
