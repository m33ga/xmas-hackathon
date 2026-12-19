"""Turns the model's answer into contract findings and counts what had to be removed.

- A finding whose target is not a provision id is dropped.
- A citation that is not a version id is rejected.
- `retrieved` is the set of version ids the run retrieved (empty in bare mode); it is counted either way.
- With `enforce` (harness mode), a citation not among them is rejected too, and a finding left with no
  citation is dropped.
- Without `enforce` (bare and rag modes), well-formed citations are kept as the model wrote them, so the
  benchmark can measure invented citations against the corpus afterwards.
"""

from dataclasses import dataclass

from coliziune.contracts import Finding, Grounding
from coliziune.contracts.ids import PROVISION_ID_RE, VERSION_ID_RE
from coliziune.harness.output import ModelReview


@dataclass(frozen=True)
class Grounded:
    findings: list[Finding]
    affected: list[str]
    grounding: Grounding


def ground(answer: ModelReview, retrieved: set[str] | None = None, *, enforce: bool = False) -> Grounded:
    retrieved = retrieved or set()
    findings: list[Finding] = []
    cited = rejected = dropped = 0
    for raw in answer.findings:
        cited += len(raw.citations)
        kept = [c for c in raw.citations if _acceptable(c, retrieved if enforce else None)]
        rejected += len(raw.citations) - len(kept)
        if not PROVISION_ID_RE.fullmatch(raw.target) or (enforce and not kept):
            dropped += 1
            continue
        findings.append(
            Finding(
                kind=raw.kind,
                severity=raw.severity,
                title=raw.title,
                explanation=raw.explanation,
                target=raw.target,
                citations=kept,
                source="model",
            )
        )
    affected = list(dict.fromkeys(a for a in answer.affected if PROVISION_ID_RE.fullmatch(a)))
    grounding = Grounding(retrieved=len(retrieved), cited=cited, rejected=rejected, dropped=dropped)
    return Grounded(findings=findings, affected=affected, grounding=grounding)


def _acceptable(citation: str, retrieved: set[str] | None) -> bool:
    if not VERSION_ID_RE.fullmatch(citation):
        return False
    return retrieved is None or citation in retrieved
