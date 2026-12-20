"""Turns the model's answer into contract findings and counts what had to be removed.

- A version id where a provision id belongs (a finding's target, `affected`) stands for its provision.
- A finding whose target is not a provision id is dropped.
- A citation that is not a version id is rejected.
- `retrieved` is the set of version ids the run retrieved (empty in bare mode); it is counted either way.
- With `enforce` (rag and harness modes), a citation not among them is rejected too, and a finding left
  with no citation is dropped. A citation of a retrieved provision with another date
  ('md/cp/art-16/alin-2@2026-12-20' when 'md/cp/art-16/alin-2@2009-04-14' was retrieved) is still counted
  as rejected, since that is what the model wrote, but it is resolved to the retrieved version of that
  provision that started last on or before that date, so the finding keeps a real citation. Only
  citations that cannot be resolved this way are `unresolved`; the repair turn is asked to fix those.
- Without `enforce` (bare mode, the benchmark's baseline "without harness"), well-formed citations are kept
  as the model wrote them, so the benchmark can measure invented citations against the corpus afterwards.
- Findings with the same kind and target are one problem: `merge` keeps the richer one (more citations;
  on a tie the check's, then the longer explanation) with the citations of both.
"""

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass

from coliziune.contracts import Finding, Grounding
from coliziune.contracts.ids import PROVISION_ID_RE, VERSION_ID_RE
from coliziune.harness.output import ModelReview


@dataclass(frozen=True)
class Grounded:
    findings: list[Finding]
    affected: list[str]
    grounding: Grounding
    unresolved: int = 0
    """Rejected citations that could not be resolved to a retrieved version (with `enforce` only)."""


def ground(answer: ModelReview, retrieved: set[str] | None = None, *, enforce: bool = False) -> Grounded:
    retrieved = retrieved or set()
    findings: list[Finding] = []
    cited = rejected = dropped = unresolved = 0
    for raw in answer.findings:
        cited += len(raw.citations)
        kept: list[str] = []
        for citation in raw.citations:
            accepted = _accept(citation, retrieved if enforce else None)
            if accepted != citation:
                rejected += 1
            if accepted is None:
                unresolved += 1
            elif accepted not in kept:
                kept.append(accepted)
        target = provision_of(raw.target)
        if target is None or (enforce and not kept):
            dropped += 1
            continue
        findings.append(
            Finding(
                kind=raw.kind,
                severity=raw.severity,
                title=raw.title,
                explanation=raw.explanation,
                target=target,
                citations=kept,
                source="model",
            )
        )
    affected = list(dict.fromkeys(p for p in map(provision_of, answer.affected) if p is not None))
    grounding = Grounding(retrieved=len(retrieved), cited=cited, rejected=rejected, dropped=dropped)
    return Grounded(findings=merge(findings), affected=affected, grounding=grounding, unresolved=unresolved)


async def guard(
    answer: ModelReview, retrieved: set[str], repair: Callable[[int], Awaitable[ModelReview]]
) -> Grounded:
    """Enforced grounding with one repair turn when some citations cannot be resolved.

    `repair(unresolved)` asks the model, in the same conversation, for the review again. A finding the first
    answer had already grounded is kept even when the repaired answer leaves it out. The counts describe the
    first answer (what the model wrote) and the findings dropped in the end.
    """
    first = ground(answer, retrieved, enforce=True)
    if not first.unresolved:
        return first
    second = ground(await repair(first.unresolved), retrieved, enforce=True)
    grounding = Grounding(
        retrieved=len(retrieved),
        cited=first.grounding.cited,
        rejected=first.grounding.rejected,
        dropped=second.grounding.dropped,
    )
    return Grounded(
        findings=merge(second.findings, first.findings),
        affected=list(dict.fromkeys([*second.affected, *first.affected])),
        grounding=grounding,
        unresolved=second.unresolved,
    )


def merge(*groups: Iterable[Finding]) -> list[Finding]:
    """Findings in order, one per (kind, target): the richer copy, with the citations of every copy."""
    merged: dict[tuple[str, str], Finding] = {}
    for group in groups:
        for finding in group:
            key = (finding.kind, finding.target)
            seen = merged.get(key)
            if seen is None:
                merged[key] = finding
                continue
            richer, other = (finding, seen) if _richness(finding) > _richness(seen) else (seen, finding)
            citations = list(dict.fromkeys([*richer.citations, *other.citations]))
            merged[key] = richer.model_copy(update={"citations": citations})
    return list(merged.values())


def provision_of(value: str) -> str | None:
    """The provision id that `value` names: itself, or the provision of a version id. None if neither."""
    if PROVISION_ID_RE.fullmatch(value):
        return value
    version = VERSION_ID_RE.fullmatch(value)
    return version.group("provision_id") if version else None


def _accept(citation: str, retrieved: set[str] | None) -> str | None:
    """The citation to keep: itself, the retrieved version it stands for (with `retrieved`), or None."""
    match = VERSION_ID_RE.fullmatch(citation)
    if match is None:
        return None
    if retrieved is None or citation in retrieved:
        return citation
    provision, day = match.group("provision_id"), match.group("valid_from")
    started = [
        version
        for version in retrieved
        if (other := VERSION_ID_RE.fullmatch(version)) is not None
        and other.group("provision_id") == provision
        and other.group("valid_from") <= day
    ]
    return max(started, key=lambda version: version.rsplit("@", 1)[1]) if started else None


def _richness(finding: Finding) -> tuple[int, bool, int]:
    """More citations first; on a tie the check's finding, a fact, then the longer explanation."""
    return len(finding.citations), finding.source == "check", len(finding.explanation)
