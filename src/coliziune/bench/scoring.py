"""Scores one review against one golden case (contract 10). Pure functions: no model grades another model.

- **Findings** are matched on kind and target, for every rule-labelled kind (`FINDING_TASKS`: broken
  reference, category change, limitation change) on every case whose task is one of them, plus the kinds
  of its expected findings. The generators label those three kinds completely (a penalty change breaks no
  reference, a repeal or a citation change changes no penalty), so a broken reference reported on a
  penalty case is a false alarm, and a review cannot score by naming the same kind on every case. Other
  kinds (undefined terms, conflicts) are not labelled, so they are neither right nor wrong. A target matches
  when it is the expected provision, a unit inside it or the unit around it (a finding on art. 189 for a
  change to art. 189 alin. (2) counts). Each expected finding matches at most one reported finding;
  repeats of the same kind and target count once.
- **Clean cases** expect no finding of their kinds: reporting one is a false alarm. A correct empty answer
  scores 1 for precision and recall, a false alarm 0 for precision.
- **`affected_provisions`** and **`question`** cases are scored on the provision ids of `affected` and of
  the citations, against `expected.affected` and `expected.answer_ids`.
- **Citations** are counted on findings the model wrote (rule-based check findings are not the model's).
  Without a corpus to ask (`in_corpus` None) the invalid count is the grounding guard's rejections. With
  one, a citation is also invalid when it is malformed or not a version in the corpus. Harness citations
  the guard rejected all count as invalid, even those that exist in the corpus: the stricter reading of
  docs/evaluation.md, which can only make the harness look worse.
"""

from collections.abc import Callable, Iterable

from coliziune.contracts import Finding, GoldenCase, ReviewResult, Scores, parse_version_id
from coliziune.contracts.ids import VERSION_ID_RE

FINDING_TASKS: frozenset[str] = frozenset({"broken_reference", "category_change", "limitation_change"})
"""Tasks that are scored on findings of their own kind."""


def scored_kinds(case: GoldenCase) -> frozenset[str]:
    kinds = {f.kind for f in case.expected.findings}
    if case.task in FINDING_TASKS:
        kinds |= FINDING_TASKS
    return frozenset(kinds)


def targets_match(found: str, expected: str) -> bool:
    """The same provision, or one inside the other."""
    return found == expected or found.startswith(expected + "/") or expected.startswith(found + "/")


def checked(findings: Iterable[Finding], kinds: frozenset[str]) -> list[tuple[str, str]]:
    """(kind, target) of the scored findings, without repeats, in report order."""
    return list(dict.fromkeys((f.kind, f.target) for f in findings if f.kind in kinds))


def model_citations(result: ReviewResult) -> list[str]:
    return [c for finding in result.findings if finding.source == "model" for c in finding.citations]


def _set_scores(expected: set[str], actual: set[str]) -> tuple[float, float]:
    matched = len(expected & actual)
    recall = matched / len(expected) if expected else 1.0
    precision = matched / len(actual) if actual else float(not expected)
    return recall, precision


def score(
    case: GoldenCase, result: ReviewResult | None, in_corpus: Callable[[str], bool] | None = None
) -> Scores:
    """Scores of one review; `result` None is a failed review, scored as one with no findings."""
    if result is not None and (case.change_set.id, case.change_set.revision) != (
        result.change_set_id,
        result.revision,
    ):
        raise ValueError("review belongs to a different change set or revision")
    kinds = scored_kinds(case)
    expected = [(f.kind, f.target) for f in case.expected.findings if f.kind in kinds]
    if result is None:
        return Scores(
            recall=0.0 if expected else None,
            false_negatives=len(expected),
            false_alarm=False if kinds and not expected else None,
            affected_recall=0.0 if case.expected.affected else None,
        )

    reported = checked(result.findings, kinds)
    unmatched = list(reported)
    true_positives = 0
    for kind, target in expected:
        hit = next((r for r in unmatched if r[0] == kind and targets_match(r[1], target)), None)
        if hit is not None:
            unmatched.remove(hit)
            true_positives += 1

    written = model_citations(result)
    if in_corpus is None:
        delivered_invalid = 0
        invalid = result.grounding.rejected
    else:
        delivered_invalid = sum(1 for c in written if not (VERSION_ID_RE.fullmatch(c) and in_corpus(c)))
        invalid = min(result.grounding.cited, result.grounding.rejected + delivered_invalid)

    affected_recall = affected_precision = None
    if case.expected.affected:
        wanted, got = set(case.expected.affected), set(result.affected)
        affected_recall = len(wanted & got) / len(wanted)
        affected_precision = len(wanted & got) / len(got) if got else None

    if case.task == "affected_provisions":
        recall, precision = _set_scores(set(case.expected.affected), set(result.affected))
    elif case.task == "question":
        cited = {str(parse_version_id(c)[0]) for f in result.findings for c in f.citations}
        recall, precision = _set_scores(set(case.expected.answer_ids), cited)
    else:
        recall = true_positives / len(expected) if expected else 1.0
        precision = true_positives / len(reported) if reported else float(not expected)

    return Scores(
        recall=recall,
        precision=precision,
        invalid_citations=invalid,
        true_positives=true_positives,
        false_positives=len(unmatched),
        false_negatives=len(expected) - true_positives,
        false_alarm=bool(reported) if kinds and not expected else None,
        affected_recall=affected_recall,
        affected_precision=affected_precision,
        citations=result.grounding.cited,
        delivered_citations=sum(len(f.citations) for f in result.findings),
        delivered_invalid=delivered_invalid,
    )
