"""Builds golden cases by script from the corpus, so expected answers are facts, not opinions.

Every case is one change set against the Criminal Code in force on `BASE_DATE`, plus what a review must
find in it. Labels come from the corpus rows and two rules of the Code, never from a model:

- `repeal_cited`: repeal a provision that others cite (reference table). Expected: `broken_reference`
  on it; the citing provisions are `affected`.
- `dangling_citation`: reword a citation so it points to a provision the corpus does not have. Expected:
  `broken_reference` on the changed provision.
- `penalty_category`: move the maximum prison term across an art. 16 threshold. Expected:
  `category_change` and `limitation_change` (art. 60 alin. (1)) on it.
- `penalty_same_category`: change the maximum prison term within its art. 16 category. Clean case.
- `repeal_uncited`: repeal an article that no provision cites, by reference or by number. Clean case.

The penalty reader here is our own and deliberately narrow: a sanction it cannot read is skipped, never
guessed. It is independent from the rule-based checks of the tool server, so the labels do not share
their bugs. Selection is seeded, so running the builder again gives the same cases.
"""

import random
import re
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from coliziune.bench.corpus import CorpusTables, Version
from coliziune.contracts import (
    AmendmentOp,
    ChangeSet,
    Expected,
    ExpectedFinding,
    GoldenCase,
    ManualOrigin,
    ProvisionId,
)
from coliziune.harness.prompts import citation

BASE_DATE = date(2026, 12, 19)
AUTHOR = uuid.UUID("00000000-0000-4000-8000-000000000001")
"""Placeholder author of manual proposals, as in tests/fixtures/changesets."""
CASE_NAMESPACE = uuid.UUID("6f0c7f43-8a43-4b8e-9f3c-1c2f0b6a9e51")
"""Change set ids are uuid5(CASE_NAMESPACE, case id), so a case keeps its change set id."""
SEED = 20261219

Category = Literal["minor", "less_serious", "serious", "especially_serious"]


def category_of(max_years: int) -> Category:
    """Criminal Code art. 16 alin. (2)-(5) by the maximum prison term: up to 2, 5, 12 years, or more."""
    if max_years <= 2:
        return "minor"
    if max_years <= 5:
        return "less_serious"
    if max_years <= 12:
        return "serious"
    return "especially_serious"


_FOLD = str.maketrans({"ş": "ș", "ţ": "ț", "Ş": "Ș", "Ţ": "Ț"})
_SANCTION_RE = re.compile(r"\bse\s+pedeps(?:ește|esc)\b")
_PRISON_WORD_RE = re.compile(r"\bînchisoare\b")
_PRISON_RE = re.compile(
    r"\bînchisoare\s+(?:pe\s+un\s+termen\s+)?"
    r"(?:de\s+la\s+(?P<low>\d+)\s+(?P<low_unit>(?:de\s+)?(?:ani|an|luni|lună)\s+)?la|de\s+p[âî]nă\s+la)\s+"
    r"(?P<high>\d+)\s+(?:de\s+)?(?:ani|an)\b"
)
_LIFE_RE = re.compile(r"\bdetențiune\s+pe\s+viață\b")
_LEGAL_PERSON = "persoana juridică"


@dataclass(frozen=True, slots=True)
class PrisonTerm:
    """The one prison term of a sanction: its bounds in years and where it is in the text."""

    low: int | None
    high: int
    start: int
    end: int
    high_start: int

    def phrase(self, text: str) -> str:
        return text[self.start : self.end]

    def phrase_with_max(self, text: str, years: int) -> str:
        """The phrase with the maximum set to `years`, e.g. "închisoare de la 3 la 7 ani"."""
        return text[self.start : self.high_start] + years_phrase(years)


def years_phrase(years: int) -> str:
    """`5 ani`, `20 de ani`: Romanian adds "de" after numbers ending in 20 to 99 or 00."""
    rest = years % 100
    return f"{years} de ani" if rest == 0 or rest >= 20 else f"{years} ani"


def prison_term(text: str) -> PrisonTerm | None:
    """The single prison term (in years) of the sanction for a natural person, or None if not that simple."""
    folded = text.translate(_FOLD).lower()  # same length as `text`, so spans carry over
    sanction = _SANCTION_RE.search(folded)
    if sanction is None or folded[: sanction.start()].rstrip().endswith(_LEGAL_PERSON):
        return None
    end = folded.find(_LEGAL_PERSON, sanction.end())
    part = folded[sanction.end() : end if end >= 0 else len(folded)]
    if _LIFE_RE.search(part) or len(_PRISON_WORD_RE.findall(part)) != 1:
        return None
    match = _PRISON_RE.search(part)
    if match is None:
        return None
    low = int(match["low"]) if match["low"] else None
    if low is not None and match["low_unit"] and re.search(r"luni|lună", match["low_unit"]):
        low = 0  # a lower bound in months is under one year
    offset = sanction.end()
    return PrisonTerm(
        low=low,
        high=int(match["high"]),
        start=offset + match.start(),
        end=offset + match.end(),
        high_start=offset + match.start("high"),
    )


_ACROSS: dict[tuple[Category, bool], int] = {
    ("minor", True): 4,
    ("less_serious", True): 7,
    ("less_serious", False): 2,
    ("serious", True): 15,
    ("serious", False): 5,
    ("especially_serious", False): 10,
}
"""New maximum (years) one art. 16 category up (True) or down (False)."""


def other_category_max(term: PrisonTerm, upward: bool) -> int | None:
    """A new maximum in the next category up or down, above the lower bound; None if there is none."""
    new = _ACROSS.get((category_of(term.high), upward))
    if new is None or new <= max(term.low or 0, 1):
        return None
    return new


def same_category_max(term: PrisonTerm) -> int | None:
    """A new maximum one year up or down that keeps the art. 16 category; None if there is none."""
    for new in (term.high + 1, term.high - 1):
        if new > max(term.low or 0, 1) and category_of(new) == category_of(term.high):
            return new
    return None


def change_set_for(case_id: str, title: str, ops: list[AmendmentOp]) -> ChangeSet:
    return ChangeSet(
        id=f"manual-{uuid.uuid5(CASE_NAMESPACE, case_id)}",
        revision=1,
        status="reviewable",
        title=title,
        origin=ManualOrigin(author=AUTHOR),
        base_date=BASE_DATE,
        ops=ops,
    )


def _title(target: str) -> str:
    """Neutral: names what changes, never what is wrong with it."""
    return f"Proiect de modificare: {citation(target)}"


def _slug(provision: str) -> str:
    return provision.removeprefix("md/cp/").replace("/", "-")


def _change_text(op: str, target: str, version: Version, find: str, new: str) -> AmendmentOp:
    """`substitute` the words, or `replace` the whole provision with the changed text."""
    if version.text.count(find) != 1:
        raise ValueError(f"{find!r} is not unique in {target}")
    if op == "substitute":
        return AmendmentOp(target=target, op="substitute", find=find, text=new, confidence="rule")
    return AmendmentOp(target=target, op="replace", text=version.text.replace(find, new), confidence="rule")


def _repeal(target: str) -> list[AmendmentOp]:
    return [AmendmentOp(target=target, op="repeal", confidence="rule")]


def repeal_cited(corpus: CorpusTables, target: str) -> GoldenCase | None:
    citing = corpus.citing(target, BASE_DATE)
    if corpus.version_at(target, BASE_DATE) is None or not citing:
        return None
    affected = sorted({c.from_provision for c in citing})
    case_id = f"cp-repeal-cited-{_slug(target)}"
    return GoldenCase(
        id=case_id,
        task="broken_reference",
        change_set=change_set_for(case_id, _title(target), _repeal(target)),
        expected=Expected(
            findings=[ExpectedFinding(kind="broken_reference", target=target)], affected=affected
        ),
        derived_from=f"reference graph: {len(affected)} provision(s) in force cite {target} or a unit in it",
        tags=["repeal_cited"],
    )


_SUPERSCRIPTS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
_ART_CITATION_RE = re.compile(r"art\.\s?(\d+)")
_ALIN_CITATION_RE = re.compile(r"alin\.\s?\((\d+)\)")


def _occurs_once(text: str, words: str) -> bool:
    pattern = re.escape(words) + rf"(?![\d{_SUPERSCRIPTS}])"
    return len(re.findall(pattern, text)) == 1 and text.count(words) == 1


def dangling_citation(
    corpus: CorpusTables, source: str, cited: str, written: str, op: str
) -> GoldenCase | None:
    """`source` cites `cited` as `written`; the change makes that citation point to a missing provision."""
    version = corpus.version_at(source, BASE_DATE)
    if version is None:
        return None
    if match := _ART_CITATION_RE.fullmatch(written):
        missing = f"md/cp/art-{match[1]}-7"
        new = f"{written}⁷"
    elif match := _ALIN_CITATION_RE.fullmatch(written):
        article = "/".join(source.split("/")[:3])
        number = len([c for c in corpus.children(article) if "/alin-" in c]) + 3
        missing = f"{article}/alin-{number}"
        new = written.replace(f"({match[1]})", f"({number})")
    else:
        return None
    if corpus.exists(missing) or not _occurs_once(version.text, written):
        return None
    case_id = f"cp-dangling-{_slug(source)}"
    return GoldenCase(
        id=case_id,
        task="broken_reference",
        change_set=change_set_for(case_id, _title(source), [_change_text(op, source, version, written, new)]),
        expected=Expected(findings=[ExpectedFinding(kind="broken_reference", target=source)]),
        derived_from=(
            f"reference graph: {source} cites {cited} as '{written}'; the change makes it cite {missing}, "
            "which the corpus does not have"
        ),
        tags=["dangling_citation"],
    )


def penalty_change(corpus: CorpusTables, target: str, op: str, *, upward: bool | None) -> GoldenCase | None:
    """`upward` None keeps the art. 16 category (a clean case); True or False crosses a threshold."""
    version = corpus.version_at(target, BASE_DATE)
    term = prison_term(version.text) if version else None
    if version is None or term is None:
        return None
    new_max = same_category_max(term) if upward is None else other_category_max(term, upward)
    if new_max is None:
        return None
    find, new = term.phrase(version.text), term.phrase_with_max(version.text, new_max)
    if version.text.count(find) != 1:
        return None
    old_category, new_category = category_of(term.high), category_of(new_max)
    case_id = f"cp-penalty-{_slug(target)}-{term.high}-to-{new_max}"
    findings = [
        ExpectedFinding(kind="category_change", target=target),
        ExpectedFinding(kind="limitation_change", target=target),
    ]
    return GoldenCase(
        id=case_id,
        task="category_change",
        change_set=change_set_for(case_id, _title(target), [_change_text(op, target, version, find, new)]),
        expected=Expected(findings=[] if upward is None else findings),
        derived_from=(
            f"art. 16 and art. 60 alin. (1): maximum prison term {term.high} -> {new_max} years, "
            f"category {old_category} -> {new_category}"
        ),
        tags=["penalty_same_category" if upward is None else "penalty_category"],
    )


_RANGE_RE = re.compile(r"\b(\d+)\s?[-\u2013]\s?(\d+)\b")  # hyphen or en dash


def _in_range(text: str, number: int) -> bool:
    return any(int(a) <= number <= int(b) for a, b in _RANGE_RE.findall(text))


def repeal_uncited(corpus: CorpusTables, article: str, texts: Sequence[Version]) -> GoldenCase | None:
    """Repeal an article that nothing cites: no reference row, its number in no other text, in no range."""
    if corpus.version_at(article, BASE_DATE) is None or corpus.citing(article, BASE_DATE):
        return None
    number = ProvisionId.parse(article).units[0].value
    if not number.isdigit():
        return None
    mentioned = re.compile(rf"\b{number}(?![\d{_SUPERSCRIPTS}])")
    inside = article + "/"
    for version in texts:
        if version.provision_id == article or version.provision_id.startswith(inside):
            continue
        if mentioned.search(version.text) or _in_range(version.text, int(number)):
            return None  # the number appears: it may be a citation the reference table missed
    case_id = f"cp-repeal-uncited-{_slug(article)}"
    return GoldenCase(
        id=case_id,
        task="broken_reference",
        change_set=change_set_for(case_id, _title(article), _repeal(article)),
        expected=Expected(),
        derived_from="reference graph and text search: nothing in force cites this article or its number",
        tags=["repeal_uncited"],
    )


@dataclass(frozen=True)
class Plan:
    """How many cases of each tag the main set gets."""

    repeal_cited: int = 16
    dangling_citation: int = 14
    penalty_category: int = 18
    penalty_same_category: int = 14
    repeal_uncited: int = 8


def build_main(corpus: CorpusTables, plan: Plan | None = None) -> list[GoldenCase]:
    """The main golden set over the whole Criminal Code, seeded, sorted by case id."""
    plan = plan or Plan()
    rng = random.Random(SEED)
    texts = corpus.versions_in_force(BASE_DATE, "md/cp/")
    units = [v.provision_id for v in texts if "/lit-" not in v.provision_id and "/pct-" not in v.provision_id]
    articles = [p for p in units if p.count("/") == 2]
    sanctioned = [
        v.provision_id
        for v in texts
        if "/lit-" not in v.provision_id
        and prison_term(v.text) is not None
        and not (v.provision_id.count("/") == 2 and corpus.children(v.provision_id))
    ]
    citations = [
        c
        for c in corpus.citations(BASE_DATE)
        if "/lit-" not in c.from_provision
        and (_ART_CITATION_RE.fullmatch(c.citation) or _ALIN_CITATION_RE.fullmatch(c.citation))
    ]

    cases: list[GoldenCase] = []
    used: set[str] = set()

    def take(pool: Sequence[Any], count: int, make: Callable[[int, Any], GoldenCase | None]) -> None:
        candidates = list(pool)
        rng.shuffle(candidates)
        made = 0
        for item in candidates:
            if made == count:
                break
            case = make(made, item)
            if case is None or case.change_set.ops[0].target in used:
                continue
            used.add(case.change_set.ops[0].target)
            cases.append(case)
            made += 1
        if made < count:
            raise ValueError(f"only {made} of {count} cases could be built")

    take(units, plan.repeal_cited, lambda _, target: repeal_cited(corpus, target))
    take(
        citations,
        plan.dangling_citation,
        lambda n, c: dangling_citation(
            corpus, c.from_provision, c.to_provision, c.citation, "substitute" if n % 2 == 0 else "replace"
        ),
    )
    take(
        sanctioned,
        plan.penalty_category,
        lambda n, target: penalty_change(
            corpus, target, "substitute" if n % 4 < 2 else "replace", upward=n % 2 == 0
        ),
    )
    take(
        sanctioned,
        plan.penalty_same_category,
        lambda n, target: penalty_change(
            corpus, target, "substitute" if n % 2 == 0 else "replace", upward=None
        ),
    )
    take(articles, plan.repeal_uncited, lambda _, article: repeal_uncited(corpus, article, texts))
    return sorted(cases, key=lambda case: case.id)
