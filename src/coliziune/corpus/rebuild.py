"""`coliziune corpus rebuild --act cp`: an act's base text from its stored gazette issue into the corpus.

The base text of a code is its last republication in the Monitorul Oficial (docs/data-pipeline.md). The
issue must already be in the raw store (`coliziune gazette sync`). The rebuild reads it column by column,
takes the act out of the issue, removes page furniture, parses the provisions, links the references within
the act and replaces everything stored for the act.

Then the laws published after the base text that amend the act are read from the stored issues (once,
into `gazette_act`) and replayed (`coliziune.corpus.consolidate`): the act as in force on any date.
"""

from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any

import psycopg

from coliziune.corpus.consolidate import laws_after, replay_laws, store_replay
from coliziune.corpus.laws import extract_laws
from coliziune.corpus.links import link
from coliziune.corpus.parse import parse_code
from coliziune.corpus.segment import act_lines, clean
from coliziune.corpus.store import ActRecord, replace_act
from coliziune.extract import pdf_text
from coliziune.sources.raw import RawStore

JOB = "corpus-rebuild"


@dataclass(frozen=True, slots=True)
class BaseText:
    act: str
    issue_id: int
    title_line: str
    """The act's bold title line in the issue, where its text starts."""
    kind: str
    number: str
    adopted_on: date
    published_on: date
    valid_from: date
    title: str
    gazette_ref: str


BASE_TEXTS: dict[str, BaseText] = {
    "cp": BaseText(
        act="cp",
        issue_id=1510,
        title_line="195 CODUL PENAL",
        kind="code",
        number="985-XV",
        adopted_on=date(2002, 4, 18),
        published_on=date(2009, 4, 14),
        valid_from=date(2009, 4, 14),
        title="Codul penal al Republicii Moldova",
        gazette_ref="MO72-74/14.04.2009 art.195",
    ),
}
"""Republished codes the corpus starts from. The Criminal Code republication (MO 72-74/2009) already
includes Law 277-XVI/2008, whose changes take effect on 24 May 2009; the replay will date them."""


class MissingSource(Exception):
    """The issue holding the base text is not in the raw store yet."""


@dataclass
class RebuildStats:
    act: str = ""
    issue: int = 0
    pages: int = 0
    lines: int = 0
    articles: int = 0
    provisions: int = 0
    references: int = 0
    external_references: int = 0
    unresolved_references: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    laws_read: dict[str, Any] = field(default_factory=dict)
    consolidation: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def rebuild(conn: psycopg.Connection, store: RawStore, act: str, *, base_only: bool = False) -> RebuildStats:
    """Store the act's base text, then (unless `base_only`) replay the laws that amended it since."""
    try:
        base = BASE_TEXTS[act]
    except KeyError:
        raise ValueError(f"no base text configured for {act!r}; known: {', '.join(BASE_TEXTS)}") from None
    row = conn.execute(
        "select d.sha256, d.path from gazette_issue g join source_document d on d.sha256 = g.source_sha256"
        " where g.id = %s",
        (base.issue_id,),
    ).fetchone()
    if row is None:
        day = base.published_on.isoformat()
        raise MissingSource(
            f"issue {base.issue_id} is not in the raw store:"
            f" run `coliziune gazette sync --since {day} --until {day}`"
        )
    sha256, path = row
    extracted = pdf_text(store.read(path))
    lines = clean(act_lines(extracted.lines, base.title_line))
    parsed = parse_code(lines, act)
    links = link(parsed.provisions, act)
    record = ActRecord(
        id=act,
        kind=base.kind,
        number=base.number,
        adopted_on=base.adopted_on,
        published_on=base.published_on,
        in_force_on=None,
        gazette_ref=base.gazette_ref,
        title=base.title,
        source_sha256=sha256,
    )
    replace_act(conn, record, parsed.provisions, links.references, base.valid_from)
    stats = RebuildStats(
        act=act,
        issue=base.issue_id,
        pages=extracted.pages,
        lines=len(lines),
        articles=sum(1 for p in parsed.provisions if p.parent_id is None),
        provisions=len(parsed.provisions),
        references=len(links.references),
        external_references=len(links.external),
        unresolved_references=links.unresolved,
        problems=parsed.problems,
    )
    if not base_only:
        read = extract_laws(conn, store, base.published_on + timedelta(days=1), date.today())
        laws = laws_after(conn, act, base.published_on)
        replay = replay_laws(act, parsed.provisions, laws)
        stats.laws_read = read.as_dict()
        stats.consolidation = store_replay(conn, act, laws, replay).as_dict()
    return stats
