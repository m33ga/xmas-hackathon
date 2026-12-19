"""Task text shared by every model and mode. No model-specific wording (docs/evaluation.md, fairness)."""

from coliziune.contracts import AmendmentOp, ChangeSet, SearchHit
from coliziune.contracts.acts import ACT_CODES
from coliziune.contracts.ids import ProvisionId

INSTRUCTIONS = """\
You review draft amendments to the law of the Republic of Moldova.

You get a change set: operations that replace, insert, repeal or reword provisions of laws in force.
Find the legal problems the change set causes:
- references that would point to provisions that no longer exist or changed meaning;
- an offence moving to another category of seriousness, or a change in limitation periods;
- removed safeguards, undefined new terms, conflicts with other provisions;
- other provisions whose meaning or effect changes.

Rules:
- Write titles and explanations in Romanian.
- Cite provisions only as version ids, '{provision id}@{YYYY-MM-DD}',
  for example 'md/cp/art-16/alin-3@2009-04-14'.
- Cite only provisions you are sure exist. If you are not sure, do not cite.
- Report each problem once. If you find no problem, return no findings.
"""

_OP_WORDS = {
    "replace": "replaced by",
    "insert": "inserted",
    "repeal": "repealed",
    "substitute": "words substituted",
    "delete_words": "words deleted",
    "append_words": "words appended",
}

_UNIT_WORDS = {"art": "art.", "alin": "alin.", "lit": "lit.", "pct": "pct."}


def citation(provision: str) -> str:
    """Human citation of a provision id, e.g. 'art. 106^1 alin. (2) Codul penal'."""
    parsed = ProvisionId.parse(provision)
    parts = []
    for unit in parsed.units:
        number = unit.value.replace("-", "^")
        shown = f"({number})" if unit.kind == "alin" else number
        parts.append(f"{_UNIT_WORDS[unit.kind]} {shown}")
    act = ACT_CODES.get(parsed.act, parsed.act)
    return " ".join([*parts, act])


def describe_op(op: AmendmentOp) -> str:
    lines = [f"- {op.target} ({citation(op.target)}): {_OP_WORDS[op.op]}"]
    if op.position is not None:
        anchor = op.position.after or op.position.before
        lines.append(f"  position: {'after' if op.position.after else 'before'} {anchor}")
    if op.find is not None:
        lines.append(f"  words: «{op.find}»")
    if op.text is not None:
        lines.append(f"  new text: «{op.text}»")
    return "\n".join(lines)


def context_block(hits: list[SearchHit]) -> str:
    """Retrieved provisions for rag mode, each labelled with the version id to cite."""
    lines = ["Provisions of the law in force that may be relevant (cite them by the version id in brackets):"]
    for hit in hits:
        heading = f" {hit.heading}" if hit.heading else ""
        lines.append(f"- [{hit.version}] {citation(hit.id)}{heading}: «{hit.snippet}»")
    return "\n".join(lines)


def change_set_prompt(change_set: ChangeSet, context: list[SearchHit] | None = None) -> str:
    lines = [
        f"Change set {change_set.id}, revision {change_set.revision}",
        f"Title: {change_set.title}",
        f"Applies to the law in force on {change_set.base_date.isoformat()}.",
    ]
    if change_set.purpose:
        lines.append(f"Purpose: {change_set.purpose}")
    lines.append("")
    lines.append("Operations:")
    lines.extend(describe_op(op) for op in change_set.ops)
    if change_set.unparsed:
        lines.append("")
        skipped = len(change_set.unparsed)
        lines.append(f"{skipped} instruction(s) could not be parsed and are not part of this review.")
    if context:
        lines.append("")
        lines.append(context_block(context))
    return "\n".join(lines)
