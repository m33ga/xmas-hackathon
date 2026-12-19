"""`render(change_set)` writes amending text that `parse` reads back into the same operations."""

import json
from pathlib import Path
from uuid import UUID

import pytest

from coliziune.amendments import ParseContext, act_title, parse, render
from coliziune.contracts import AmendmentOp, ChangeSet, ManualOrigin, Position

FIXTURES = Path(__file__).parents[1] / "fixtures" / "changesets"
CONTEXT = ParseContext(source_act="proiect-2026-1", act=None)
DASH = "\u2013"


def _op(target: str, op: str, **fields: object) -> AmendmentOp:
    return AmendmentOp(target=target, op=op, confidence="rule", **fields)  # type: ignore[arg-type]


def _insert(target: str, text: str, *, after: str | None = None, before: str | None = None) -> AmendmentOp:
    return _op(target, "insert", text=text, position=Position(after=after, before=before))


def _change_set(*ops: AmendmentOp) -> ChangeSet:
    return ChangeSet(
        id="manual-00000000-0000-4000-8000-000000000002",
        revision=1,
        status="reviewable",
        title="Test",
        origin=ManualOrigin(author=UUID("00000000-0000-4000-8000-000000000001")),
        base_date="2026-12-19",  # type: ignore[arg-type]
        ops=list(ops),
    )


def _key(op: AmendmentOp) -> tuple[object, ...]:
    return (op.target, op.op, op.text, op.find, op.position)


def _assert_round_trip(change_set: ChangeSet) -> str:
    text = render(change_set)
    result = parse(text, CONTEXT)
    assert result.unparsed == [], text
    assert [_key(op) for op in result.ops] == [_key(op) for op in change_set.ops], text
    for parsed, original in zip(result.ops, change_set.ops, strict=True):
        assert parsed.confidence == "rule"
        if original.source is not None:
            assert parsed.source is not None
    return text


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.json")), ids=lambda p: p.stem)
def test_fixture_round_trip(path: Path) -> None:
    _assert_round_trip(ChangeSet.model_validate(json.loads(path.read_text(encoding="utf-8"))))


HAND_BUILT: dict[str, ChangeSet] = {
    "replace article": _change_set(
        _op(
            "md/cp/art-63",
            "replace",
            text="Articolul 63. Amenda\n(1) Amenda este o sancțiune pecuniară.\n"
            "(2) Amenda se stabilește în unități convenționale.",
        ),
    ),
    "replace letter": _change_set(
        _op("md/cp/art-112/alin-1/lit-b", "replace", text="b) actele de violență;"),
    ),
    "repeal": _change_set(
        _op("md/cp/art-64", "repeal"),
        _op("md/cp/art-284/alin-5", "repeal"),
        _op("md/cp/art-284/alin-6", "repeal"),
        _op("md/cp/art-243/alin-3/lit-c", "repeal"),
        _op("md/cp/art-243/alin-3/lit-d", "repeal"),
        _op("md/cp/art-243/alin-3/lit-e", "repeal"),
    ),
    "substitute": _change_set(
        _op("md/cp/art-21/alin-3", "substitute", find="16 ani", text="14 ani"),
        _op("md/cp/art-334/alin-2", "substitute", find="de la 3 la 7 ani", text="de la 5 la 10 ani"),
        _op("md/cp/art-334/alin-3", "substitute", find="de la 3 la 7 ani", text="de la 5 la 10 ani"),
        _op("md/cp/art-346", "substitute", find="fraza a doua", text="dispoziția"),
    ),
    "delete words": _change_set(
        _op("md/cp/art-60/alin-1", "delete_words", find="sau cu amendă"),
        _op("md/cp/art-333/alin-1", "delete_words", find="cu privarea"),
        _op("md/cp/art-333/alin-2", "delete_words", find="cu privarea"),
    ),
    "append words": _change_set(
        _op("md/cp/art-112/alin-1/lit-b", "append_words", text=", descendență"),
        _op("md/cp/art-284/alin-1", "append_words", text="și cu amendă"),
        _op("md/cp/art-284/alin-2", "append_words", text="și cu amendă"),
    ),
    "insert units": _change_set(
        _insert("md/cp/art-75/alin-4", "(4) Al patrulea.", after="md/cp/art-75/alin-3"),
        _insert("md/cp/art-75/alin-5", "(5) Al cincilea.", after="md/cp/art-75/alin-4"),
        _insert("md/cp/art-243/alin-3/lit-a-1", "a¹) nouă;", after="md/cp/art-243/alin-3/lit-a"),
        _insert("md/cp/art-73-1", "Articolul 73¹. Primul\nText unu.", after="md/cp/art-73"),
        _insert("md/cp/art-73-2", "Articolul 73². Al doilea\nText doi.", after="md/cp/art-73-1"),
    ),
    "insert out of numbering": _change_set(
        _insert("md/cp/art-72-1", "Articolul 72¹. Nou\nText.", after="md/cp/art-71"),
        _insert("md/cp/art-284/alin-2-1", "(2¹) Nou.", after="md/cp/art-284/alin-3"),
        _insert("md/cp/art-243/alin-3/lit-a-1", "a¹) nouă;", after="md/cp/art-243/alin-3/lit-b"),
    ),
    "insert before": _change_set(
        _insert("md/cp/art-4-1", "Articolul 4¹. Nou\nText.", before="md/cp/art-5"),
        _insert("md/cp/art-5/alin-1-1", "(1¹) Nou.", before="md/cp/art-5/alin-2"),
        _insert("md/cp/art-243/alin-3/lit-a", "a) prima;", before="md/cp/art-243/alin-3/lit-b"),
    ),
    "several acts": _change_set(
        _op("md/cp/art-21/alin-3", "substitute", find="16 ani", text="14 ani"),
        _op("md/lege-2007-121/art-26/alin-1/lit-g", "repeal"),
        _insert("md/lege-2007-121/pct-3-1", "3¹) punct nou;", after="md/lege-2007-121/pct-3"),
        _op("md/cf/art-102/alin-1", "replace", text="(1) Cota este de 12%."),
    ),
}


@pytest.mark.parametrize("name", HAND_BUILT)
def test_hand_built_round_trip(name: str) -> None:
    _assert_round_trip(HAND_BUILT[name])


def test_render_wording() -> None:
    text = render(HAND_BUILT["repeal"])
    assert text.startswith(
        f"Art. I. {DASH} Codul penal se modifică după cum urmează:\n1. Articolul 64 se abrogă."
    )
    assert "2. La articolul 284, alineatele (5) și (6) se abrogă." in text
    assert "3. La articolul 243 alineatul (3), literele c), d) și e) se abrogă." in text


def test_render_insert_wording() -> None:
    text = render(HAND_BUILT["insert units"])
    assert (
        "1. Articolul 75 se completează cu alineatele (4) și (5) cu următorul cuprins:\n"
        "„(4) Al patrulea.\n(5)" in text
    )
    assert "2. Articolul 243 alineatul (3) se completează cu litera a¹) cu următorul cuprins:" in text
    assert "3. După articolul 73 se introduce articolul 73¹ cu următorul cuprins:" in text
    assert "4. După articolul 73¹ se introduce articolul 73² cu următorul cuprins:" in text
    explicit = render(HAND_BUILT["insert out of numbering"])
    assert (
        "2. La articolul 284, după alineatul (3) se introduce alineatul (2¹) cu următorul cuprins:"
        in explicit
    )


def test_render_names_each_act_in_its_own_article() -> None:
    text = render(HAND_BUILT["several acts"])
    assert f"Art. II. {DASH} Legea nr. 121/2007 se modifică după cum urmează:" in text
    assert f"Art. III. {DASH} Codul fiscal se modifică după cum urmează:" in text


def test_render_adds_missing_marker_to_new_text() -> None:
    change_set = _change_set(_insert("md/cp/art-75/alin-4", "Text fără număr.", after="md/cp/art-75/alin-3"))
    assert "„(4) Text fără număr.”" in render(change_set)


def test_act_title() -> None:
    assert act_title("cp") == "Codul penal"
    assert act_title("lege-2024-1") == "Legea nr. 1/2024"
