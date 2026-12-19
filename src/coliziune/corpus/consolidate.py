"""Consolidation (docs/data-pipeline.md): the laws that amended a code since its base text, replayed.

For every law read from the gazette (`gazette_act`) and published after the base text, the articles that
amend the code (`Art. I. - Codul penal ... se modifică ...`, or an `Articol unic`) are parsed with the
amendment parser of workstream 2 (contract 3). Laws are replayed in order of entry into force; each gives
new versions of the provisions it changed. Every operation is recorded in `amendment`: applied, or not
with the reason. Instructions the parser could not read are recorded too, with the parser's reason.
"""

import logging
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from coliziune.amendments import ParseContext, parse
from coliziune.amendments.units import find_act
from coliziune.contracts import AmendmentOp, Unparsed
from coliziune.corpus.in_force import InForce, in_force
from coliziune.corpus.links import link
from coliziune.corpus.parse import Provision
from coliziune.corpus.replay import Replay, Version
from coliziune.corpus.store import content_hash

log = logging.getLogger(__name__)

_ARTICLE_RE = re.compile(
    r"^(?:Art(?:\.|icolul)\s*[IVXLC]+\.?|Articol(?:ul)?\s+unic\.?)\s*[–-]\s*",  # noqa: RUF001 (as printed)
    re.MULTILINE,
)
_INTRO_CHARS = 400


@dataclass(frozen=True, slots=True)
class Law:
    act_id: str
    title: str
    adopted_on: date | None
    published_on: date
    gazette_ref: str
    source_sha256: str | None
    in_force: InForce
    ops: tuple[AmendmentOp, ...]
    unparsed: tuple[Unparsed, ...]


def amending_parts(text: str, act: str) -> list[str]:
    """The articles of a law that amend `act`, each with its own heading."""
    starts = [m.start() for m in _ARTICLE_RE.finditer(text)]
    if not starts:
        return [text] if find_act(text[:_INTRO_CHARS]) == act else []
    parts = [text[s:e] for s, e in zip(starts, [*starts[1:], len(text)], strict=True)]
    return [part for part in parts if find_act(part[:_INTRO_CHARS]) == act]


def law_changes(text: str, law_id: str, act: str) -> tuple[list[AmendmentOp], list[Unparsed]]:
    ops: list[AmendmentOp] = []
    unparsed: list[Unparsed] = []
    for part in amending_parts(text, act):
        result = parse(part, ParseContext(source_act=law_id, act=act))
        ops += [op for op in result.ops if op.target.startswith(f"md/{act}/")]
        unparsed += result.unparsed
    return ops, unparsed


def laws_after(conn: psycopg.Connection, act: str, after: date) -> list[Law]:
    """Laws read from the gazette, published after `after`, that amend `act`; in replay order."""
    rows = conn.execute(
        "select a.act_id, a.title, a.adopted_on, a.text, g.published_on, g.number, a.entry, g.source_sha256"
        " from gazette_act a join gazette_issue g on g.id = a.issue_id where g.published_on > %s and"
        " a.text <> ''"
        " order by g.published_on, g.id, a.entry",
        (after,),
    ).fetchall()
    laws = []
    for act_id, title, adopted_on, text, published_on, number, entry, sha in rows:
        ops, unparsed = law_changes(text, act_id, act)
        if not ops and not unparsed:
            continue
        laws.append(
            Law(
                act_id=act_id,
                title=title,
                adopted_on=adopted_on,
                published_on=published_on,
                gazette_ref=f"MO{number}/{published_on.strftime('%d.%m.%Y')} art.{entry}",
                source_sha256=sha,
                in_force=in_force(text, published_on),
                ops=tuple(ops),
                unparsed=tuple(unparsed),
            )
        )
    laws.sort(key=lambda law: (law.in_force.on, law.published_on))
    return laws


@dataclass
class ConsolidationStats:
    laws: int = 0
    laws_with_exceptions: list[str] = field(default_factory=list)
    in_force_basis: dict[str, int] = field(default_factory=dict)
    ops: int = 0
    applied: int = 0
    not_applied: int = 0
    unparsed: int = 0
    versions: int = 0
    new_provisions: int = 0
    reasons: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def replay_laws(act: str, provisions: Sequence[Provision], laws: Sequence[Law]) -> Replay:
    replay = Replay.from_provisions(act, provisions)
    for law in laws:
        replay.apply_law(law.act_id, law.in_force.on, law.ops)
    return replay


def store_replay(
    conn: psycopg.Connection, act: str, laws: Sequence[Law], replay: Replay
) -> ConsolidationStats:
    """Write the laws, their operations and the new versions. Expects the base text already stored."""
    stats = ConsolidationStats(laws=len(laws))
    stats.in_force_basis = dict(Counter(law.in_force.basis for law in laws))
    stats.laws_with_exceptions = [law.act_id for law in laws if law.in_force.exceptions]
    with conn.transaction():
        conn.execute(
            "delete from amendment where amending_act in (select id from act where kind = 'law')"
            " and (op->>'target' like %s or op->>'act' = %s)",
            (f"md/{act}/%", act),
        )
        for law in laws:
            conn.execute(
                "insert into act (id, kind, number, adopted_on, published_on, in_force_on, gazette_ref,"
                " title,"
                " source_sha256) values (%s, 'law', %s, %s, %s, %s, %s, %s, %s)"
                " on conflict (id) do update set adopted_on = excluded.adopted_on,"
                " published_on = excluded.published_on, in_force_on = excluded.in_force_on,"
                " gazette_ref = excluded.gazette_ref, title = excluded.title, source_sha256 ="
                " excluded.source_sha256",
                (
                    law.act_id,
                    law.act_id.rsplit("-", 1)[1],
                    law.adopted_on,
                    law.published_on,
                    law.in_force.on,
                    law.gazette_ref,
                    law.title,
                    law.source_sha256,
                ),
            )
        with conn.cursor() as cur:
            cur.executemany(
                "insert into amendment (amending_act, op, applied, problem) values (%s, %s, %s, %s)",
                [(r.law, Jsonb(r.op.model_dump(mode="json")), r.applied, r.problem) for r in replay.results],
            )
            cur.executemany(
                "insert into amendment (amending_act, op, applied, problem) values (%s, %s, false, %s)",
                [
                    (law.act_id, Jsonb({"act": act, "unparsed": u.model_dump(mode="json")}), u.reason)
                    for law in laws
                    for u in law.unparsed
                ],
            )
        ordinals = replay.ordinals()
        new = sorted(replay.new_provisions(), key=lambda n: n.id.count("/"))
        with conn.cursor() as cur:
            cur.executemany(
                "insert into provision (id, act_id, parent_id, ordinal, heading) values (%s, %s, %s, %s, %s)"
                # A unit new to the replayed text may be stored already, e.g. repealed before a snapshot
                " on conflict (id) do update set ordinal = excluded.ordinal, heading = excluded.heading",
                [(n.id, act, n.parent, ordinals[n.id], n.heading) for n in new],
            )
            cur.executemany(
                "update provision set ordinal = %s, heading = coalesce(%s, heading) where id = %s",
                [
                    (ordinals[pid], node.heading, pid)
                    for pid, node in replay.nodes.items()
                    if pid in replay.base_ids
                ],
            )
        _store_versions(conn, act, replay.versions, set(replay.nodes))
    stats.ops = len(replay.results)
    stats.applied = sum(r.applied for r in replay.results)
    stats.not_applied = stats.ops - stats.applied
    stats.unparsed = sum(len(law.unparsed) for law in laws)
    stats.versions = len(replay.versions)
    stats.new_provisions = len(new)
    stats.reasons = dict(Counter(_reason_kind(r.problem) for r in replay.results if r.problem).most_common())
    return stats


def _store_versions(conn: psycopg.Connection, act: str, versions: Sequence[Version], known: set[str]) -> None:
    for version in sorted(versions, key=lambda v: (v.valid_from, v.provision_id)):
        conn.execute(
            "update provision_version set valid_to = %s"
            " where provision_id = %s and valid_from < %s and (valid_to is null or valid_to > %s)",
            (version.valid_from, version.provision_id, version.valid_from, version.valid_from),
        )
        conn.execute(
            "insert into provision_version (provision_id, valid_from, valid_to, text, amended_by,"
            " content_hash)"
            " values (%s, %s, null, %s, %s, %s) on conflict (provision_id, valid_from) do update set"
            " text = excluded.text, amended_by = excluded.amended_by, content_hash = excluded.content_hash",
            (
                version.provision_id,
                version.valid_from,
                version.text,
                version.amended_by,
                content_hash(version.text),
            ),
        )
    rows = []
    for v in versions:
        if not v.text:
            continue
        own = Provision(v.provision_id, None, 0, None, v.text, _own_text(v.text, v.provision_id, known))
        rows += [
            (r.from_provision, v.valid_from, r.to_provision, r.citation)
            for r in link([own], act, known).references
        ]
    with conn.cursor() as cur:
        cur.executemany(
            "insert into reference (from_provision, from_valid_from, to_provision, citation) values (%s,"
            " %s, %s, %s)",
            rows,
        )


def _own_text(text: str, pid: str, known: set[str]) -> str:
    """The unit's own words: all of it for a unit without sub-units, else its first line and sanctions."""
    if not any(other.startswith(pid + "/") for other in known):
        return text
    lines = text.split("\n")
    return "\n".join([lines[0], *(line for line in lines[1:] if line.startswith("se pedeps"))])


def _reason_kind(problem: str) -> str:
    return re.sub(r"[: ]+(md/\S+|„.*)$", "", problem).strip()
