"""`from_edits` against provision versions in Postgres, through `PostgresText`."""

from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest

from coliziune.amendments import EditsRejected, PostgresText, StaleEdits, TextVersion, from_edits
from coliziune.contracts import ProposalDraft
from coliziune.db import apply_migrations, connect

ACT = "lege-1999-998"
ART = f"md/{ACT}/art-1"
VERSIONS = [
    # provision, valid_from, valid_to, text
    (f"{ART}/alin-1", date(2010, 1, 1), None, "(1) Text în vigoare din 2010."),
    (f"{ART}/alin-2", date(2010, 1, 1), date(2027, 1, 1), "(2) Text vechi."),
    (f"{ART}/alin-2", date(2027, 1, 1), None, "(2) Text nou din 2027."),
    (f"{ART}/alin-3", date(2010, 1, 1), date(2020, 1, 1), "(3) Text abrogat în 2020."),
    (f"{ART}/alin-3", date(2020, 1, 1), None, ""),
]
BASE = date(2026, 12, 19)


@pytest.fixture
def text() -> Iterator[PostgresText]:
    with connect(autocommit=True) as conn:
        apply_migrations(conn)
        _cleanup(conn)
        conn.execute(
            "insert into act (id, kind, number, title) values (%s, 'law', '998', 'Legea de test')", (ACT,)
        )
        conn.execute("insert into provision (id, act_id, ordinal) values (%s, %s, 1)", (ART, ACT))
        for ordinal, pid in enumerate(dict.fromkeys(v[0] for v in VERSIONS), start=1):
            conn.execute(
                "insert into provision (id, act_id, parent_id, ordinal) values (%s, %s, %s, %s)",
                (pid, ACT, ART, ordinal),
            )
        for pid, valid_from, valid_to, body in VERSIONS:
            conn.execute(
                "insert into provision_version (provision_id, valid_from, valid_to, text, content_hash)"
                " values (%s, %s, %s, %s, md5(%s))",
                (pid, valid_from, valid_to, body, body),
            )
        yield PostgresText(conn)
        _cleanup(conn)


def _cleanup(conn: Any) -> None:
    conn.execute("delete from provision_version where provision_id like %s", (f"md/{ACT}/%",))
    conn.execute("delete from provision where act_id = %s and parent_id is not null", (ACT,))
    conn.execute("delete from provision where act_id = %s", (ACT,))
    conn.execute("delete from act where id = %s", (ACT,))


def _draft(*edits: dict[str, Any]) -> ProposalDraft:
    return ProposalDraft.model_validate(
        {"title": "Test", "base_date": BASE.isoformat(), "edits": list(edits)}
    )


@pytest.mark.integration
def test_version_at_and_latest(text: PostgresText) -> None:
    assert text.version_at(f"{ART}/alin-1", BASE) == TextVersion(
        date(2010, 1, 1), "(1) Text în vigoare din 2010."
    )
    assert text.version_at(f"{ART}/alin-2", BASE) == TextVersion(date(2010, 1, 1), "(2) Text vechi.")
    assert text.version_at(f"{ART}/alin-2", date(2027, 1, 1)).text == "(2) Text nou din 2027."
    assert text.version_at(f"{ART}/alin-3", BASE) is None  # repealed
    assert text.version_at(f"{ART}/alin-3", date(2015, 1, 1)).text == "(3) Text abrogat în 2020."
    assert text.version_at(f"{ART}/alin-9", BASE) is None
    assert text.latest(f"{ART}/alin-2") == TextVersion(date(2027, 1, 1), "(2) Text nou din 2027.")
    assert text.latest(f"{ART}/alin-3") == TextVersion(date(2020, 1, 1), "")
    assert text.latest(f"{ART}/alin-9") is None


@pytest.mark.integration
def test_from_edits_builds_ops(text: PostgresText) -> None:
    ops = from_edits(
        _draft(
            {"action": "edit", "target": f"{ART}/alin-1", "text": "(1) Text propus."},
            {
                "action": "insert",
                "target": f"{ART}/alin-1-1",
                "position": {"after": f"{ART}/alin-1"},
                "text": "(1¹) Nou.",
            },
        ),
        text,
    )
    assert [(op.op, op.target) for op in ops] == [("replace", f"{ART}/alin-1"), ("insert", f"{ART}/alin-1-1")]


@pytest.mark.integration
def test_edit_on_a_provision_changed_after_the_base_date_is_stale(text: PostgresText) -> None:
    with pytest.raises(StaleEdits) as raised:
        from_edits(_draft({"action": "edit", "target": f"{ART}/alin-2", "text": "(2) Altceva."}), text)
    (stale,) = raised.value.stale
    assert stale.current_version == f"{ART}/alin-2@2027-01-01"
    assert stale.current_text == "(2) Text nou din 2027."


@pytest.mark.integration
def test_repealed_and_unknown_units_are_rejected(text: PostgresText) -> None:
    with pytest.raises(EditsRejected) as raised:
        from_edits(
            _draft(
                {"action": "repeal", "target": f"{ART}/alin-3"},
                {
                    "action": "insert",
                    "target": f"{ART}/alin-1",
                    "position": {"after": f"{ART}/alin-9"},
                    "text": "(1) X",
                },
                {
                    "action": "insert",
                    "target": f"{ART}/alin-5",
                    "position": {"after": f"{ART}/alin-4"},
                    "text": "(5) X",
                },
            ),
            text,
        )
    assert not isinstance(raised.value, StaleEdits)
    assert [(r.target, r.kind) for r in raised.value.rejections] == [
        (f"{ART}/alin-3", "missing"),
        (f"{ART}/alin-1", "exists"),
        (f"{ART}/alin-5", "anchor_missing"),
    ]
