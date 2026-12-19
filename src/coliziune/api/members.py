"""Member accounts (`member` table). Only members propose changes; reading is open to everyone.

A token is 32 random bytes, shown once when the member is added. Only its SHA-256 is stored: the token is
random and long, so a slow password hash would add nothing.
"""

import hashlib
import secrets
from dataclasses import dataclass
from typing import Literal
from uuid import UUID, uuid4

import psycopg

Role = Literal["member", "admin"]


@dataclass(frozen=True)
class Member:
    id: UUID
    name: str
    role: str
    active: bool


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def add_member(conn: psycopg.Connection, name: str, role: Role = "member") -> tuple[Member, str]:
    """Create a member and return it with its token, which is not stored and cannot be shown again."""
    token = secrets.token_urlsafe(32)
    member = Member(id=uuid4(), name=name, role=role, active=True)
    conn.execute(
        "insert into member (id, name, role, token_hash, active, created_at)"
        " values (%s, %s, %s, %s, true, now())",
        (member.id, name, role, token_hash(token)),
    )
    return member, token


def authenticate(conn: psycopg.Connection, token: str) -> Member | None:
    """The active member holding this token, or None."""
    row = conn.execute(
        "select id, name, role, active from member where token_hash = %s and active", (token_hash(token),)
    ).fetchone()
    return Member(*row) if row else None


def get_member(conn: psycopg.Connection, member_id: UUID) -> Member | None:
    row = conn.execute("select id, name, role, active from member where id = %s", (member_id,)).fetchone()
    return Member(*row) if row else None


def list_members(conn: psycopg.Connection) -> list[Member]:
    rows = conn.execute("select id, name, role, active from member order by created_at").fetchall()
    return [Member(*row) for row in rows]


def deactivate(conn: psycopg.Connection, member_id: UUID) -> bool:
    """Revoke a member's token. Their proposals stay. Returns False for an unknown id."""
    return conn.execute("update member set active = false where id = %s", (member_id,)).rowcount == 1
