"""The replay engine: operations of amending laws turned into versions of the code."""

from datetime import date

import pytest

from coliziune.contracts import AmendmentOp, Position
from coliziune.contracts.ids import ProvisionId
from coliziune.corpus.parse import Provision
from coliziune.corpus.replay import Replay, find_block, find_spans, parse_fragment

ART = "Articolul 326. Traficul de influență"
ALIN1 = "(1) Primirea de bani,\nse pedepsesc cu închisoare de pînă la 3 ani."
ALIN2 = (
    "(2) Aceleași acțiuni, săvîrșite:\nb) de două persoane;\nc) cu primirea în proporții mari,\n"
    "se pedepsesc cu închisoare de la 2 la 6 ani."
)
ALIN3 = "(3) Acțiunile prevăzute la alin.(1) sau (2), săvîrșite:\na) cu primirea deosebit de mari;"


def code() -> Replay:
    rows = [
        ("md/cp/art-326", None, "\n".join([ART, ALIN1, ALIN2, ALIN3]), "Traficul de influență"),
        ("md/cp/art-326/alin-1", "md/cp/art-326", ALIN1, None),
        ("md/cp/art-326/alin-2", "md/cp/art-326", ALIN2, None),
        ("md/cp/art-326/alin-2/lit-b", "md/cp/art-326/alin-2", "b) de două persoane;", None),
        ("md/cp/art-326/alin-2/lit-c", "md/cp/art-326/alin-2", "c) cu primirea în proporții mari,", None),
        ("md/cp/art-326/alin-3", "md/cp/art-326", ALIN3, None),
        ("md/cp/art-326/alin-3/lit-a", "md/cp/art-326/alin-3", "a) cu primirea deosebit de mari;", None),
    ]
    return Replay.from_provisions("cp", [Provision(i, p, 0, h, t, "") for i, p, t, h in rows])


def op(
    kind: str, target: str, text: str | None = None, find: str | None = None, after: str | None = None
) -> AmendmentOp:
    position = Position(after=after) if after else None
    return AmendmentOp(target=target, op=kind, text=text, find=find, position=position, confidence="rule")


D1, D2 = date(2012, 2, 3), date(2014, 2, 25)


def test_replace_an_alineat_with_new_letters_rewrites_the_article() -> None:
    replay = code()
    new = (
        "(2) Acțiunile prevăzute la alin. (1):\nb) săvîrșite de două persoane;\nd) urmate de influența"
        " promisă\n"
        "se pedepsesc cu închisoare de la 2 la 6 ani."
    )
    (result,) = replay.apply_law("lege-2011-245", D1, [op("replace", "md/cp/art-326/alin-2", new)])
    assert result.applied
    nodes = replay.nodes
    assert nodes["md/cp/art-326/alin-2"].text == new
    assert nodes["md/cp/art-326/alin-2/lit-c"].text == ""  # gone from the new text: repealed
    assert nodes["md/cp/art-326/alin-2/lit-d"].text == "d) urmate de influența promisă"
    assert nodes["md/cp/art-326"].text == "\n".join([ART, ALIN1, new, ALIN3])
    changed = {v.provision_id for v in replay.versions}
    assert changed == {
        "md/cp/art-326",
        "md/cp/art-326/alin-2",
        "md/cp/art-326/alin-2/lit-b",
        "md/cp/art-326/alin-2/lit-c",
        "md/cp/art-326/alin-2/lit-d",
    }
    assert all(v.valid_from == D1 and v.amended_by == "lege-2011-245" for v in replay.versions)


def test_insert_after_an_anchor_and_by_number_when_the_anchor_is_gone() -> None:
    replay = code()
    results = replay.apply_law(
        "lege-2011-245",
        D1,
        [
            op(
                "insert",
                "md/cp/art-326/alin-1-1",
                "(1¹) Promisiunea de bunuri,\nse pedepsește cu amendă.",
                after="md/cp/art-326/alin-1",
            ),
            op(
                "insert",
                "md/cp/art-326/alin-2/lit-a-1",
                "a¹) de un funcționar;",
                after="md/cp/art-326/alin-2/lit-a",
            ),
        ],
    )
    assert [r.applied for r in results] == [True, True]
    lines = replay.nodes["md/cp/art-326"].text.split("\n")
    assert lines[3] == "(1¹) Promisiunea de bunuri," and lines[5].startswith("(2)")
    alin2 = replay.nodes["md/cp/art-326/alin-2"].text.split("\n")
    assert alin2[:2] == [
        "(2) Aceleași acțiuni, săvîrșite:",
        "a¹) de un funcționar;",
    ]  # before b): by its number
    assert {n.id for n in replay.new_provisions()} == {
        "md/cp/art-326/alin-1-1",
        "md/cp/art-326/alin-2/lit-a-1",
    }
    assert replay.ordinals()["md/cp/art-326/alin-1-1"] == 2 and replay.ordinals()["md/cp/art-326"] == 326


def test_words_are_found_across_spelling_and_spacing_and_replaced_where_they_are() -> None:
    replay = code()
    results = replay.apply_law(
        "lege-2011-245",
        D1,
        [
            op("substitute", "md/cp/art-326/alin-3", "alin. (1), (1¹) sau (2)", find="alin. (1) sau (2)"),
            op("substitute", "md/cp/art-326/alin-2", "proporții deosebit de mari", find="proporții mari"),
            op("delete_words", "md/cp/art-326/alin-1", find="de bani"),
        ],
    )
    assert [r.problem for r in results] == [None, None, None]
    assert replay.nodes["md/cp/art-326/alin-3"].text.startswith(
        "(3) Acțiunile prevăzute la alin. (1), (1¹) sau (2),"
    )
    assert replay.nodes["md/cp/art-326/alin-2/lit-c"].text == "c) cu primirea în proporții deosebit de mari,"
    assert replay.nodes["md/cp/art-326/alin-1"].text.startswith("(1) Primirea,")
    assert find_spans("până la 3 ani", "pînă  la") == [(0, 7)]


def test_append_goes_before_the_final_full_stop_and_repeal_removes_the_block() -> None:
    replay = code()
    results = replay.apply_law(
        "lege-2013-326",
        D2,
        [
            op("append_words", "md/cp/art-326/alin-1", ", cu privarea de dreptul de a ocupa funcții"),
            op("repeal", "md/cp/art-326/alin-3"),
        ],
    )
    assert all(r.applied for r in results)
    assert replay.nodes["md/cp/art-326/alin-1"].text.endswith(
        "pînă la 3 ani, cu privarea de dreptul de a ocupa funcții."
    )
    assert (
        replay.nodes["md/cp/art-326/alin-3"].text == ""
        and replay.nodes["md/cp/art-326/alin-3/lit-a"].text == ""
    )
    assert "(3)" not in replay.nodes["md/cp/art-326"].text
    assert replay.nodes["md/cp/art-326"].text.endswith("de la 2 la 6 ani.")


def test_a_caption_only_replacement_keeps_the_body() -> None:
    replay = code()
    (result,) = replay.apply_law(
        "l", D1, [op("replace", "md/cp/art-326", "Articolul 326. Traficul de influență nou")]
    )
    assert result.applied
    assert replay.nodes["md/cp/art-326"].heading == "Traficul de influență nou"
    assert replay.nodes["md/cp/art-326"].text.split("\n")[1:] == [
        *ALIN1.split("\n"),
        *ALIN2.split("\n"),
        *ALIN3.split("\n"),
    ]
    assert replay.nodes["md/cp/art-326/alin-1"].text == ALIN1  # the sub-units are untouched


def test_inapplicable_operations_change_nothing_and_say_why() -> None:
    replay = code()
    before = {pid: n.text for pid, n in replay.nodes.items()}
    results = replay.apply_law(
        "l",
        D1,
        [
            op("replace", "md/cp/art-999", "Articolul 999. Nou\nText."),
            op("substitute", "md/cp/art-326/alin-1", "x", find="cuvinte care nu sunt"),
            op("insert", "md/cp/art-326/alin-1", "(1) Din nou.", after="md/cp/art-326/alin-2"),
            op("substitute", "md/cpp/art-1", "x", find="y"),  # another act: ignored
        ],
    )
    assert [r.problem for r in results] == [
        "target not in force: md/cp/art-999",
        "words not found in md/cp/art-326/alin-1: „cuvinte care nu sunt”",
        "target already exists: md/cp/art-326/alin-1",
    ]
    assert {pid: n.text for pid, n in replay.nodes.items()} == before
    assert replay.versions == []


def test_two_laws_in_force_the_same_day_give_one_version() -> None:
    replay = code()
    replay.apply_law("a", D1, [op("delete_words", "md/cp/art-326/alin-1", find="de bani")])
    replay.apply_law("b", D1, [op("substitute", "md/cp/art-326/alin-1", "Pretinderea", find="Primirea")])
    alin1 = [v for v in replay.versions if v.provision_id == "md/cp/art-326/alin-1"]
    assert len(alin1) == 1 and alin1[0].amended_by == "b" and alin1[0].text.startswith("(1) Pretinderea,")


def test_parse_fragment_and_blocks() -> None:
    units = parse_fragment(
        "cp", ProvisionId.parse("md/cp/art-181-1"), "Articolul 181¹. Coruperea\n(1) Oferirea\n(2) Fapta"
    )
    assert [u.id for u in units] == ["md/cp/art-181-1", "md/cp/art-181-1/alin-1", "md/cp/art-181-1/alin-2"]
    with pytest.raises(Exception, match="is for md/cp/art-182"):
        parse_fragment("cp", ProvisionId.parse("md/cp/art-181-1"), "Articolul 182. Altul\nText")
    assert find_block("a\nbc\nb", "b") == (5, 6)  # whole lines only


def test_new_text_holding_amending_instructions_is_not_applied() -> None:
    """Several changes read as one put the instructions themselves in the new text: never paste them in."""
    replay = code()
    before = {pid: n.text for pid, n in replay.nodes.items()}
    garbled = "de la 2000 la 3000”, iar textul „de la 2000 la 4000” \u2013 cu textul „de la 4000 la 6000"
    results = replay.apply_law("l", D1, [op("substitute", "md/cp/art-326/alin-1", garbled, find="de bani")])
    assert [r.problem for r in results] == [
        "the new text holds amending instructions: several changes were read as one"
    ]
    assert {pid: n.text for pid, n in replay.nodes.items()} == before
