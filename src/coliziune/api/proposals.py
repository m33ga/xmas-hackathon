"""Manual proposals: a member's draft (contract 4a) becomes a stored change set revision (contract 4)."""

from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb

from coliziune.amendments.postgres import PostgresText
from coliziune.amendments.proposals import from_edits
from coliziune.contracts import ChangeSet, ProposalDraft
from coliziune.contracts.change_set import ManualOrigin, manual_change_set_id


class UnknownProposal(LookupError):
    """No manual proposal with that id."""


class NotTheAuthor(PermissionError):
    """Only the author of a proposal submits its revisions."""


def _build(
    change_set_id: str, revision: int, author: UUID, draft: ProposalDraft, conn: psycopg.Connection
) -> ChangeSet:
    ops = from_edits(draft, PostgresText(conn))  # raises StaleEdits / EditsRejected
    return ChangeSet(
        id=change_set_id,
        revision=revision,
        status="reviewable",
        title=draft.title,
        origin=ManualOrigin(author=author, from_bill=draft.from_bill),
        base_date=draft.base_date,
        purpose=draft.purpose,
        ops=ops,
    )


def _save(conn: psycopg.Connection, change_set: ChangeSet) -> None:
    conn.execute(
        "insert into change_set (id, revision, bill_id, body, created_at) values (%s, %s, null, %s, now())",
        (change_set.id, change_set.revision, Jsonb(change_set.model_dump(mode="json"))),
    )


def create_proposal(conn: psycopg.Connection, author: UUID, draft: ProposalDraft) -> ChangeSet:
    """Revision 1 of a new proposal. The caller commits."""
    change_set = _build(manual_change_set_id(uuid4()), 1, author, draft, conn)
    _save(conn, change_set)
    return change_set


def add_revision(conn: psycopg.Connection, proposal_id: str, author: UUID, draft: ProposalDraft) -> ChangeSet:
    """The next revision of the author's proposal. The caller commits."""
    row = conn.execute(
        "select revision, body from change_set where id = %s and id like 'manual-%%'"
        " order by revision desc limit 1 for update",
        (proposal_id,),
    ).fetchone()
    if row is None:
        raise UnknownProposal(f"no proposal {proposal_id!r}")
    latest = ChangeSet.model_validate(row[1])
    if not isinstance(latest.origin, ManualOrigin) or latest.origin.author != author:
        raise NotTheAuthor(f"only the author submits revisions of {proposal_id}")
    change_set = _build(proposal_id, row[0] + 1, author, draft, conn)
    _save(conn, change_set)
    return change_set
