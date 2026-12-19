"""Deterministic task-specific scoring for stored review results (contract 10)."""

from coliziune.contracts import GoldenCase, ReviewResult, Scores, parse_version_id


def score(case: GoldenCase, result: ReviewResult) -> Scores:
    if (case.change_set.id, case.change_set.revision) != (result.change_set_id, result.revision):
        raise ValueError("review belongs to a different change set or revision")

    if case.task == "affected_provisions":
        expected = set(case.expected.affected)
        actual = set(result.affected)
    elif case.task == "question":
        expected = set(case.expected.answer_ids)
        actual = {str(parse_version_id(citation)[0]) for f in result.findings for citation in f.citations}
    else:
        # Contract 10 matches the kind and target, not prose, severity, or duplicate findings.
        expected = {f.target for f in case.expected.findings if f.kind == case.task}
        actual = {f.target for f in result.findings if f.kind == case.task}

    matched = len(expected & actual)
    recall = matched / len(expected) if expected else 1.0
    precision = matched / len(actual) if actual else float(not expected)
    return Scores(recall=recall, precision=precision, invalid_citations=result.grounding.rejected)
