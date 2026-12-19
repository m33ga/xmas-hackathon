"""`coliziune ops seed-demo`: demo members and manual proposals on the current Criminal Code. Idempotent.

Proposals go through the same code as POST /proposals (`create_proposal`, then `enqueue`), so the demo shows
exactly what a member would get. Each proposal edits one paragraph of the text in force today: its prison
term is changed by a substitution on the stored text, so the proposal stays valid whatever version the corpus
holds. The terms are picked to cross the category limits of art. 16, which the review should notice.
"""

import re
import secrets
from dataclasses import dataclass
from datetime import date
from uuid import UUID

import psycopg

from coliziune.amendments.proposals import EditsRejected, StaleEdits
from coliziune.api.members import add_member, token_hash
from coliziune.api.proposals import create_proposal
from coliziune.api.queue import enqueue
from coliziune.contracts import ProposalDraft

PRISON_TERM = re.compile(r"(închisoare de )(?:pînă|până)( la )\d+( ani?)")
"""`închisoare de până la N ani` in either spelling of â/î (the corpus keeps the text as published)."""


@dataclass(frozen=True)
class DemoMember:
    name: str
    role: str = "member"


@dataclass(frozen=True)
class DemoProposal:
    author: str
    title: str
    purpose: str
    target: str
    years: int
    """The new maximum prison term."""


MEMBERS = (DemoMember("Demo - Ana Popescu"), DemoMember("Demo - Ion Rusu"))
PROPOSALS = (
    DemoProposal(
        author="Demo - Ana Popescu",
        title="Pedeapsă mai aspră pentru furt",
        purpose="Majorarea pedepsei maxime cu închisoarea pentru furt la 6 ani, pentru a descuraja recidiva.",
        target="md/cp/art-186/alin-1",
        years=6,
    ),
    DemoProposal(
        author="Demo - Ion Rusu",
        title="Pedeapsă mai blândă pentru traficul de influență",
        purpose="Reducerea pedepsei maxime cu închisoarea pentru traficul de influență la 1 an.",
        target="md/cp/art-326/alin-1",
        years=1,
    ),
)


class DemoError(RuntimeError):
    """The corpus does not have what a demo proposal edits."""


def new_text(current: str, years: int) -> str:
    """The paragraph with its maximum prison term set to `years`; DemoError if it names none."""
    unit = "an" if years == 1 else "ani"
    changed, count = PRISON_TERM.subn(lambda m: f"{m[1]}până{m[2]}{years} {unit}", current, count=1)
    if count == 0:
        raise DemoError("no 'închisoare de până la N ani' in the text")
    return changed


def _member(conn: psycopg.Connection, demo: DemoMember, rotate: bool) -> tuple[UUID, str | None]:
    """The demo member's id, and a token when one was made now."""
    row = conn.execute(
        "select id from member where name = %s and active order by created_at limit 1", (demo.name,)
    ).fetchone()
    if row is None:
        member, token = add_member(conn, demo.name, demo.role)  # type: ignore[arg-type]
        return member.id, token
    if not rotate:
        return row[0], None
    token = secrets.token_urlsafe(32)
    conn.execute("update member set token_hash = %s where id = %s", (token_hash(token), row[0]))
    return row[0], token


def _current(conn: psycopg.Connection, provision_id: str, today: date) -> str:
    row = conn.execute(
        "select text from provision_version where provision_id = %s and valid_from <= %s"
        " and (valid_to is null or valid_to > %s) order by valid_from desc limit 1",
        (provision_id, today, today),
    ).fetchone()
    if row is None or not row[0]:
        raise DemoError(f"{provision_id} is not in force in the corpus; run `coliziune corpus rebuild` first")
    return str(row[0])


def seed(conn: psycopg.Connection, model: str, *, rotate_tokens: bool = False) -> list[str]:
    """Create what is missing and return a report. The caller commits."""
    today = date.today()
    report: list[str] = []
    members: dict[str, UUID] = {}
    for demo in MEMBERS:
        member_id, token = _member(conn, demo, rotate_tokens)
        members[demo.name] = member_id
        if token:
            report.append(f"member {demo.name} ({member_id}) token: {token}")
        else:
            report.append(f"member {demo.name} ({member_id}) exists; --rotate-tokens gives it a new token")
    for proposal in PROPOSALS:
        author = members[proposal.author]
        existing = conn.execute(
            "select id from change_set where id like 'manual-%%' and body->>'title' = %s"
            " and body->'origin'->>'author' = %s order by revision desc limit 1",
            (proposal.title, str(author)),
        ).fetchone()
        if existing is None:
            text = new_text(_current(conn, proposal.target, today), proposal.years)
            draft = ProposalDraft.model_validate(
                {
                    "title": proposal.title,
                    "purpose": proposal.purpose,
                    "base_date": today,
                    "edits": [{"action": "edit", "target": proposal.target, "text": text}],
                }
            )
            try:
                change_set = create_proposal(conn, author, draft)
            except (StaleEdits, EditsRejected) as error:
                raise DemoError(f"{proposal.title}: {error}") from error
            change_set_id = change_set.id
            report.append(f"proposal {change_set_id}: {proposal.title} ({proposal.target})")
        else:
            change_set_id = existing[0]
            report.append(f"proposal {change_set_id}: {proposal.title} exists")
        reviewed = conn.execute(
            "select id, status from review where change_set_id = %s order by created_at desc limit 1",
            (change_set_id,),
        ).fetchone()
        if reviewed is None:
            review_id = enqueue(conn, change_set_id, None, model)
            report.append(f"  review {review_id} queued ({model}, harness)")
        else:
            report.append(f"  review {reviewed[0]} {reviewed[1]}")
    return report
