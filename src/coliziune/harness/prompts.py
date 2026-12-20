"""Task text shared by every model and mode. No model-specific wording (docs/evaluation.md, fairness)."""

from collections.abc import Iterable
from typing import Any

from coliziune.contracts import AmendmentOp, ChangeSet, Finding, SearchHit
from coliziune.contracts.acts import ACT_CODES
from coliziune.contracts.ids import ProvisionId
from coliziune.harness.results import as_list, result_text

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
        text = hit.snippet if hit.snippet else "(repealed: no text in force)"
        lines.append(f"- [{hit.version}] {citation(hit.id)}{heading}: «{text}»")
    return "\n".join(lines)


def citable_block(versions: Iterable[str], heading: str = "Version ids you may cite") -> str:
    """The version ids a finding may cite, one per line with the readable reference."""
    ordered = sorted(set(versions))
    if not ordered:
        return f"{heading}: none."
    lines = [f"{heading}:"]
    lines += [f"- {version} ({citation(version.split('@', 1)[0])})" for version in ordered]
    return "\n".join(lines)


def repair_message(unresolved: int, allowed: Iterable[str]) -> str:
    """The one repair turn: same conversation, the exact ids to cite."""
    return (
        f"{unresolved} citation(s) in your review are not version ids from this conversation and will be "
        "removed. Return the whole review again. Keep every finding you can support, replacing each wrong "
        "citation with the matching version id from this list, copied exactly; drop a finding only if "
        "nothing in the list supports it.\n" + citable_block(allowed)
    )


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


CITING_RULES = """
Every finding must cite at least one version id that appears in this conversation, copied exactly.
The date in a version id is the day that version took effect, not the date of the change set:
never write a version id yourself. Cite the provisions the problem rests on: the changed provision and
the provisions whose rule it breaks or changes. Citations not listed in this conversation will be removed.
"""

RAG_RULES = CITING_RULES
"""Rag mode: the model cites the provisions pasted into the prompt."""

HARNESS_RULES = (
    """
You also have tools that read the law in force. Use them to check what the change set affects:
who cites a changed provision, the definitions it relies on, related provisions.
"""
    + CITING_RULES
)

STRUCTURED_TOOLS_INTRO = """
To call a tool, answer with {"action": "call", "tool": <name>, "args": {...}}; you get its result as the
next message. When you are done, answer with {"action": "finish", "review": {...}}.
Tools:
"""


def tools_block(descriptions: dict[str, str], schemas: dict[str, dict[str, Any]]) -> str:
    """Tool list for models without native tool calling. `as_of` is left out: the harness sets it."""
    lines = [STRUCTURED_TOOLS_INTRO.strip()]
    for name, description in descriptions.items():
        properties = schemas.get(name, {}).get("properties", {})
        required = set(schemas.get(name, {}).get("required", []))
        args = [f"{arg}{'' if arg in required else '?'}" for arg in properties if arg != "as_of"]
        summary = description.strip().splitlines()[0] if description.strip() else ""
        lines.append(f"- {name}({', '.join(args)}): {summary}")
    return "\n".join(lines)


def harness_prompt(
    change_set: ChangeSet,
    current: dict[str, Any],
    checks: list[Finding],
    citing: dict[str, Any],
    budget: int,
    retrieved: Iterable[str] = (),
) -> str:
    """The change set plus what the procedure fetched before the model's own tool calls."""
    lines = [change_set_prompt(change_set)]
    if current:
        lines += ["", f"Current text of the changed provisions, as of {change_set.base_date}:"]
        for provision, view in current.items():
            if isinstance(view, dict) and "version" in view:
                lines.append(f"- [{view['version']}] {citation(provision)}: «{view.get('text', '')}»")
            else:
                lines.append(f"- {citation(provision)}: {result_text(view)}")
    if checks:
        lines += ["", "Rule-based checks already found these problems (facts; do not repeat them):"]
        for check in checks:
            cites = f" (cites {', '.join(check.citations)})" if check.citations else ""
            lines.append(f"- {check.severity} {check.kind} on {check.target}: {check.title}{cites}")
    if any(citing.values()):
        lines += ["", "Provisions that cite the changed ones:"]
        for provision, hits in citing.items():
            for hit in as_list(hits):
                if isinstance(hit, dict):
                    lines.append(
                        f"- [{hit.get('version')}] cites {citation(provision)} as "
                        f"'{hit.get('citation', '')}': «{hit.get('snippet', '')}»"
                    )
    lines += ["", citable_block(retrieved, "Version ids you may cite so far")]
    lines += ["", f"You may make up to {budget} tool calls to look for other affected provisions."]
    return "\n".join(lines)
