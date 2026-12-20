import json
from functools import cache
from pathlib import Path

import pytest

from coliziune.contracts import ApplyResult, ChangeSet, CitingHit, Finding, ProvisionView, SearchHit
from tests.tools.record_responses import CHANGE_SETS, RECORDINGS, planned_calls, recordings

RERUN = "run `uv run python -m tests.tools.record_responses`"
RESULT_MODELS = {
    "get_provision": ProvisionView,
    "who_cites": CitingHit,
    "search_text": SearchHit,
    "search_semantic": SearchHit,
    "apply_change_set": ApplyResult,
    "run_checks": Finding,
}


@cache
def expected() -> dict[Path, str]:
    return recordings()


def test_every_change_set_has_a_recording():
    change_sets = {path.name for path in CHANGE_SETS.glob("*.json")}

    assert {path.name for path in RECORDINGS.glob("*.json")} == change_sets, RERUN


@pytest.mark.parametrize("name", sorted(path.name for path in CHANGE_SETS.glob("*.json")))
def test_recording_is_up_to_date(name: str):
    path = RECORDINGS / name

    assert path.exists(), f"no recording for {name}: {RERUN}"
    assert path.read_text(encoding="utf-8") == expected()[path], f"{name} is out of date: {RERUN}"


@pytest.mark.parametrize("path", sorted(RECORDINGS.glob("*.json")), ids=lambda path: path.stem)
def test_recorded_results_follow_the_contracts(path: Path):
    recording = json.loads(path.read_text(encoding="utf-8"))

    for call in recording["calls"]:
        if "error" in call:
            assert call["error"].startswith(f"Error executing tool {call['tool']}: ")
            continue
        model = RESULT_MODELS[call["tool"]]
        result = call["result"]
        for item in result if isinstance(result, list) else [result]:
            model.model_validate(item)


def test_penalty_cut_recording_has_the_text_in_force_and_who_cites_it():
    recording = json.loads((RECORDINGS / "manual-cp-326-penalty-cut.json").read_text(encoding="utf-8"))
    calls: dict = {}
    for call in recording["calls"]:
        calls.setdefault(call["tool"], call)  # the first call of each tool: the per-operation query

    assert calls["get_provision"]["result"]["version"] == "md/cp/art-326/alin-1@2009-04-14"
    assert [hit["from_id"] for hit in calls["who_cites"]["result"]] == ["md/cp/art-326/alin-3"]
    assert calls["search_text"]["result"][0]["id"].startswith("md/cp/art-326")
    searched = [c for c in recording["calls"] if c["tool"] == "search_semantic"]
    assert any(hit["id"].startswith("md/cp/art-60") for c in searched for hit in c["result"])


def test_planned_calls_ask_who_cites_once_per_target():
    change_set = ChangeSet.model_validate_json(
        (CHANGE_SETS / "manual-cp-326-penalty-cut.json").read_text(encoding="utf-8")
    )
    twice = change_set.model_copy(update={"ops": change_set.ops * 2})

    who_cites = [arguments["id"] for tool, arguments in planned_calls(twice) if tool == "who_cites"]

    assert who_cites == ["md/cp/art-326/alin-1"]
