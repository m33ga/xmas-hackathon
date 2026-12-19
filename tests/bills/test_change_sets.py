"""Change set builder: ops resolved against an in-memory corpus, revisions, and storage in Postgres."""

import json
from datetime import date
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from coliziune.bills.change_sets import (
    BillText,
    InMemoryCorpus,
    PostgresCorpus,
    bill_source_act,
    build_change_set,
    latest_change_set,
    resolve_ops,
    save_change_set,
)
from coliziune.contracts import AmendmentOp, ChangeSet, Position

TEXTS = Path(__file__).parents[1] / "amendments" / "texts"
FIXTURES = Path(__file__).parents[1] / "fixtures" / "changesets"
BASE = date(2026, 12, 19)
IN_FORCE = date(2009, 5, 12)
BILL_363_ID = UUID("d2b9afa7-df7e-4907-8c53-9f50acaa82b4")


def bill_363(text: str | None = None, title: str = "Proiect 363") -> BillText:
    return BillText(
        bill_id=BILL_363_ID,
        registration_number=363,
        registered_on=date(2026, 11, 20),
        title=title,
        purpose="Combaterea call-centrelor",
        text=text if text is not None else (TEXTS / "bill-363-2026.txt").read_text(encoding="utf-8"),
    )


def criminal_code(*units: tuple[str, str]) -> InMemoryCorpus:
    corpus = InMemoryCorpus()
    for unit, text in units:
        corpus.add(f"md/cp/{unit}", text, IN_FORCE)
    return corpus


def code_for_363() -> InMemoryCorpus:
    return criminal_code(
        ("art-190", "Articolul 190. Delapidarea averii străine"),
        ("art-284", "Articolul 284. Crearea sau conducerea unei organizații criminale"),
        ("art-284/alin-1", "(1) Crearea sau conducerea unei organizații criminale ..."),
        ("art-284/alin-2", "(2) Aceleași acțiuni săvârșite de o persoană publică ..."),
        ("art-284/alin-3", "(3) Aderarea și participarea la o organizație criminală ..."),
    )


def reasons(change_set: ChangeSet) -> list[str]:
    return [entry.reason for entry in change_set.unparsed]


# Bill 363 against a small Criminal Code


def test_bill_363_resolves_every_op() -> None:
    change_set = build_change_set(bill_363(), code_for_363(), BASE, previous=None)

    assert change_set is not None
    assert change_set.id == "bill-363-2026"
    assert change_set.revision == 1
    assert change_set.status == "reviewable"
    assert change_set.base_date == BASE
    assert change_set.origin.kind == "bill"
    assert change_set.origin.bill_id == BILL_363_ID
    assert change_set.unparsed == []
    expected = json.loads((FIXTURES / "bill-363-2026.json").read_text(encoding="utf-8"))
    assert [(op.op, op.target) for op in change_set.ops] == [(o["op"], o["target"]) for o in expected["ops"]]
    assert {op.source.act for op in change_set.ops if op.source} == {"proiect-2026-363"}


def test_bill_source_act_names_the_bill() -> None:
    assert bill_source_act(363, date(2026, 11, 20)) == "proiect-2026-363"


def test_act_not_consolidated_makes_the_change_set_not_reviewable() -> None:
    corpus = InMemoryCorpus()
    corpus.add("md/cf/art-1", "Articolul 1. ...", IN_FORCE)

    change_set = build_change_set(bill_363(), corpus, BASE, previous=None)

    assert change_set is not None
    assert change_set.status == "not_reviewable"
    assert change_set.ops == []
    assert reasons(change_set) == ["act not consolidated: cp"] * 4
    assert all(entry.quote for entry in change_set.unparsed)


def test_missing_anchor_and_existing_target_go_to_unparsed() -> None:
    corpus = criminal_code(
        ("art-284/alin-1", "(1) ..."),
        ("art-284/alin-2-1", "(2¹) already there"),
        ("art-284/alin-3", "(3) ..."),
        ("art-284/alin-4", "(4) already there"),
    )

    change_set = build_change_set(bill_363(), corpus, BASE, previous=None)

    assert change_set is not None
    assert [op.target for op in change_set.ops] == ["md/cp/art-284/alin-3"]
    assert reasons(change_set) == [
        "anchor not in force on 2026-12-19: md/cp/art-190",
        "target already exists on 2026-12-19: md/cp/art-284/alin-2-1",
        "target already exists on 2026-12-19: md/cp/art-284/alin-4",
    ]


def test_versions_are_taken_at_the_base_date() -> None:
    corpus = code_for_363()
    corpus.add("md/cp/art-284/alin-4", "(4) in force until 2025", IN_FORCE, date(2025, 1, 1))

    assert build_change_set(bill_363(), corpus, date(2024, 6, 1), None).unparsed != []
    assert build_change_set(bill_363(), corpus, BASE, None).unparsed == []


# Bill 261 article I against a partial Criminal Code


def code_for_261() -> InMemoryCorpus:
    corpus = criminal_code(
        ("art-21/alin-3", "(3) Persoana juridică, cu excepția autorităților publice, răspunde penal ..."),
        ("art-21/alin-4", "(4) Persoana juridică răspunde penal pentru infracțiunile ..."),
        ("art-21/alin-5", "(5) ..."),
        ("art-34/alin-6", "(6) already there"),
        ("art-63", "Articolul 63. Categoriile pedepselor"),
        ("art-73", "Articolul 73. Privarea persoanei juridice de dreptul de a exercita o anumită activitate"),
        ("art-112/alin-1/lit-b", "b) ..."),
        ("art-346", "Articolul 346. Acțiunile intenționate îndreptate împotriva unei\n  națiuni ..."),
    )
    corpus.add("md/cp/art-60/alin-1", "", IN_FORCE)  # repealed
    return corpus


def bill_261() -> BillText:
    return BillText(
        bill_id=uuid4(),
        registration_number=261,
        registered_on=date(2026, 9, 1),
        title="Proiect 261",
        purpose=None,
        text=(TEXTS / "bill-261-2026-art-I.txt").read_text(encoding="utf-8"),
    )


def test_bill_261_resolves_some_ops_and_explains_the_rest() -> None:
    change_set = build_change_set(bill_261(), code_for_261(), BASE, previous=None)

    assert change_set is not None
    assert change_set.status == "reviewable"
    resolved = [(op.op, op.target) for op in change_set.ops]
    assert resolved == [
        ("substitute", "md/cp/art-21/alin-3"),
        ("insert", "md/cp/art-21/alin-6"),
        ("replace", "md/cp/art-63"),
        ("insert", "md/cp/art-73-1"),
        ("insert", "md/cp/art-73-2"),
        ("insert", "md/cp/art-73-3"),
        ("insert", "md/cp/art-73-4"),
        ("insert", "md/cp/art-73-5"),
        ("append_words", "md/cp/art-112/alin-1/lit-b"),
        ("substitute", "md/cp/art-346"),
        ("append_words", "md/cp/art-346"),
    ]
    found = reasons(change_set)
    assert found[0].startswith("heading change")  # from the parser
    assert "words not found in md/cp/art-21/alin-4: „cu excepția autorităților publice”" in found
    assert "target already exists on 2026-12-19: md/cp/art-34/alin-6" in found
    assert "target not in force on 2026-12-19: md/cp/art-60/alin-1" in found
    assert "target not in force on 2026-12-19: md/cp/art-73/alin-1" in found
    assert "anchor not in force on 2026-12-19: md/cp/art-73/alin-2" in found
    assert len(change_set.ops) + len(change_set.unparsed) == 35 + 1  # 35 parsed ops, 1 parser unparsed
    assert all(entry.quote for entry in change_set.unparsed)


def test_ops_on_a_unit_inserted_by_the_same_bill() -> None:
    corpus = criminal_code(("art-1", "Articolul 1. ..."))
    inserted = "md/cp/art-1-1"
    ops = [
        AmendmentOp(
            target=inserted,
            op="insert",
            text="Art 1-1",
            position=Position(after="md/cp/art-1"),
            confidence="rule",
        ),
        AmendmentOp(target=inserted, op="append_words", text=", și altele", confidence="rule"),
        AmendmentOp(target=inserted, op="delete_words", find="Art", confidence="rule"),
    ]

    resolved, rejected = resolve_ops(ops, corpus, BASE)

    assert [op.op for op in resolved] == ["insert", "append_words"]
    assert [entry.reason for entry in rejected] == ["target not in force on 2026-12-19: md/cp/art-1-1"]
    assert rejected[0].quote == "delete_words md/cp/art-1-1"


# Revisions


def test_same_text_gives_no_new_revision() -> None:
    first = build_change_set(bill_363(), code_for_363(), BASE, previous=None)
    assert first is not None

    assert build_change_set(bill_363(), code_for_363(), BASE, previous=first) is None
    assert build_change_set(bill_363(), code_for_363(), date(2027, 1, 5), previous=first) is None


def test_changed_text_gives_the_next_revision() -> None:
    first = build_change_set(bill_363(), code_for_363(), BASE, previous=None)
    assert first is not None
    text = bill_363().text.replace("de la 7 la 15 ani", "de la 8 la 15 ani")

    second = build_change_set(bill_363(text), code_for_363(), BASE, previous=first)

    assert second is not None
    assert second.revision == 2
    assert second.id == first.id


def test_changed_title_gives_the_next_revision() -> None:
    first = build_change_set(bill_363(), code_for_363(), BASE, previous=None)
    assert first is not None

    second = build_change_set(bill_363(title="Titlu nou"), code_for_363(), BASE, previous=first)

    assert second is not None
    assert second.revision == 2


def test_changed_corpus_gives_the_next_revision() -> None:
    first = build_change_set(bill_363(), criminal_code(("art-284/alin-3", "(3) ...")), BASE, previous=None)
    assert first is not None

    second = build_change_set(bill_363(), code_for_363(), BASE, previous=first)

    assert second is not None
    assert second.revision == 2
    assert second.unparsed == []


def test_previous_of_another_bill_is_rejected() -> None:
    other = build_change_set(bill_261(), code_for_261(), BASE, previous=None)
    assert other is not None

    with pytest.raises(ValueError, match="bill-261-2026"):
        build_change_set(bill_363(), code_for_363(), BASE, previous=other)


# Postgres

TEST_ACT = "lege-1999-999"
LAW_TEXT = """Articolul I. - Legea nr. 999/1999 cu privire la teste (Monitorul Oficial al Republicii Moldova,
1999, nr. 1, art. 1), cu modificările ulterioare, se modifică după cum urmează:
1. La articolul 2, alineatul (1) va avea următorul cuprins:
„(1) Text nou.”
2. La articolul 3 alineatul (1), cuvintele „vechi” se substituie cu cuvintele „noi”."""


@pytest.fixture
def conn():
    from coliziune.db import apply_migrations, connect

    with connect() as conn:
        apply_migrations(conn)
        _cleanup(conn)
        conn.execute(
            "insert into act (id, kind, number, title) values (%s, 'law', '999', 'Legea de test')",
            (TEST_ACT,),
        )
        provisions = [
            (f"md/{TEST_ACT}/art-2", None, 2),
            (f"md/{TEST_ACT}/art-2/alin-1", f"md/{TEST_ACT}/art-2", 1),
            (f"md/{TEST_ACT}/art-3", None, 3),
            (f"md/{TEST_ACT}/art-3/alin-1", f"md/{TEST_ACT}/art-3", 1),
        ]
        for pid, parent, ordinal in provisions:
            conn.execute(
                "insert into provision (id, act_id, parent_id, ordinal) values (%s, %s, %s, %s)",
                (pid, TEST_ACT, parent, ordinal),
            )
        versions = [
            (f"md/{TEST_ACT}/art-2/alin-1", date(2000, 1, 1), None, "(1) Text inițial."),
            (f"md/{TEST_ACT}/art-3/alin-1", date(2000, 1, 1), date(2010, 1, 1), "(1) Text fără cuvânt."),
            (f"md/{TEST_ACT}/art-3/alin-1", date(2010, 1, 1), None, "(1) Text vechi."),
        ]
        for pid, valid_from, valid_to, text in versions:
            conn.execute(
                "insert into provision_version (provision_id, valid_from, valid_to, text, content_hash)"
                " values (%s, %s, %s, %s, 'test')",
                (pid, valid_from, valid_to, text),
            )
        conn.commit()
        try:
            yield conn
        finally:
            conn.rollback()
            _cleanup(conn)
            conn.commit()


def _cleanup(conn) -> None:
    conn.execute("delete from change_set where id = 'bill-999-1999'")
    conn.execute("delete from bill where registration_number = 999 and title = 'Proiect de test'")
    conn.execute("delete from provision_version where provision_id like %s", (f"md/{TEST_ACT}/%",))
    conn.execute("delete from provision where act_id = %s and parent_id is not null", (TEST_ACT,))
    conn.execute("delete from provision where act_id = %s", (TEST_ACT,))
    conn.execute("delete from act where id = %s", (TEST_ACT,))


def _insert_bill(conn) -> UUID:
    bill_id = uuid4()
    conn.execute(
        "insert into bill (id, registration_number, registered_on, title, authors, details, content_hash,"
        " updated_at) values (%s, 999, '1999-05-01', 'Proiect de test', '[]', '{}', 'test', now())",
        (bill_id,),
    )
    return bill_id


@pytest.mark.integration
def test_postgres_corpus_reads_versions_in_force(conn) -> None:
    corpus = PostgresCorpus(conn)
    alin = f"md/{TEST_ACT}/art-3/alin-1"

    assert corpus.has_act(TEST_ACT)
    assert not corpus.has_act("lege-1999-998")
    assert corpus.version_at(alin, date(2009, 12, 31)) == (date(2000, 1, 1), "(1) Text fără cuvânt.")
    assert corpus.version_at(alin, date(2010, 1, 1)) == (date(2010, 1, 1), "(1) Text vechi.")
    assert corpus.version_at(alin, date(1999, 12, 31)) is None
    assert corpus.version_at(f"md/{TEST_ACT}/art-9", BASE) is None


@pytest.mark.integration
def test_build_save_and_reload_revisions(conn) -> None:
    bill_id = _insert_bill(conn)
    bill = BillText(bill_id, 999, date(1999, 5, 1), "Proiect de test", None, LAW_TEXT)
    corpus = PostgresCorpus(conn)

    assert latest_change_set(conn, "bill-999-1999") is None
    first = build_change_set(bill, corpus, BASE, previous=None)
    assert first is not None
    assert [op.op for op in first.ops] == ["replace", "substitute"]
    save_change_set(conn, first)
    conn.commit()

    stored = latest_change_set(conn, "bill-999-1999")
    assert stored == first
    assert build_change_set(bill, corpus, BASE, previous=stored) is None

    before = build_change_set(bill, corpus, date(2005, 1, 1), previous=stored)
    assert before is not None
    assert before.revision == 2
    assert [entry.reason for entry in before.unparsed] == [
        f"words not found in md/{TEST_ACT}/art-3/alin-1: „vechi”"
    ]
    save_change_set(conn, before)
    conn.commit()

    assert latest_change_set(conn, "bill-999-1999") == before
    row = conn.execute(
        "select bill_id from change_set where id = 'bill-999-1999' and revision = 2"
    ).fetchone()
    assert row[0] == bill_id


@pytest.mark.parametrize(
    ("in_force", "find"),
    [
        ("se pedepsește cu închisoare de pînă la 5 ani.", "de până la 5 ani"),  # printed before 1993
        ("se pedepsește cu închisoare de până la 5 ani.", "de pînă la 5 ani"),  # a bill in the old spelling
    ],
)
def test_words_are_found_in_either_spelling(in_force: str, find: str) -> None:
    corpus = InMemoryCorpus()
    corpus.add("md/cp/art-334/alin-2", f"(2) Aceeași acțiune {in_force}", date(2009, 4, 14))
    op = AmendmentOp(
        target="md/cp/art-334/alin-2", op="substitute", find=find, text="de până la 3 ani", confidence="rule"
    )
    resolved, rejected = resolve_ops([op], corpus, BASE)
    assert (resolved, rejected) == ([op], [])
