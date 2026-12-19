"""Examples from docs/contracts.md, with "..." placeholders replaced by realistic values."""

from typing import Any

import pytest

AMENDMENT_OP: dict[str, Any] = {
    "schema_version": 1,
    "target": "md/cp/art-326/alin-1",
    "op": "replace",
    "text": "(1) Pretinderea, acceptarea sau primirea de către o persoană care are influență asupra "
    "unei persoane publice se pedepsește cu închisoare de până la 5 ani.",
    "position": None,
    "find": None,
    "source": {
        "act": "lege-2024-1",
        "unit": "art. I pct. 5",
        "quote": "La articolul 326, alineatul (1) va avea următorul cuprins: (1) Pretinderea ...",
    },
    "confidence": "rule",
}

UNPARSED: dict[str, Any] = {
    "quote": "La articolul 90 din Legea nr. 100/2017, cuvintele «în termen» se exclud.",
    "reason": "Legea nr. 100/2017 is not consolidated",
}

CHANGE_SET: dict[str, Any] = {
    "schema_version": 1,
    "id": "bill-484-2026",
    "revision": 1,
    "status": "reviewable",
    "title": "Proiectul de lege pentru modificarea articolului 102 din Codul fiscal",
    "origin": {"kind": "bill", "bill_id": "13273374-7799-4689-8965-4279d9dedb68"},
    "base_date": "2026-12-18",
    "purpose": "Text from the bill's explanatory note, when available",
    "ops": [
        {
            "schema_version": 1,
            "target": "md/cf/art-102/alin-14",
            "op": "insert",
            "text": "(14) Prevederile alineatului (10) se aplică și persoanelor fizice.",
            "position": {"after": "md/cf/art-102/alin-13"},
            "find": None,
            "source": {
                "act": "lege-2024-1",
                "unit": "art. I pct. 2",
                "quote": "Articolul 102 se completează cu alineatul (14) cu următorul cuprins: ...",
            },
            "confidence": "rule",
        }
    ],
    "unparsed": [UNPARSED],
}

PROPOSAL_DRAFT: dict[str, Any] = {
    "title": "Pedeapsă mai mică pentru corupere pasivă",
    "purpose": "optional",
    "base_date": "2026-12-19",
    "from_bill": None,
    "edits": [
        {
            "action": "edit",
            "target": "md/cp/art-326/alin-1",
            "text": "(1) Pretinderea, acceptarea sau primirea se pedepsește cu închisoare de până la 5 ani.",
        },
        {
            "action": "insert",
            "target": "md/cp/art-326/alin-1-1",
            "position": {"after": "md/cp/art-326/alin-1"},
            "text": "(1¹) Aceeași faptă săvârșită repetat se pedepsește cu închisoare de până la 7 ani.",
        },
        {"action": "repeal", "target": "md/cp/art-326/alin-3"},
    ],
}

FINDING: dict[str, Any] = {
    "kind": "category_change",
    "severity": "high",
    "title": "Offence moves to a less serious category",
    "explanation": "The maximum penalty falls from 7 to 5 years, so under art. 16 the offence becomes "
    "'mai puțin gravă' and the limitation period shortens.",
    "target": "md/cp/art-326/alin-1",
    "citations": ["md/cp/art-16/alin-3@2009-04-14", "md/cp/art-60/alin-1@2009-04-14"],
    "source": "check",
}

REVIEW_REQUEST: dict[str, Any] = {
    "change_set_id": "bill-484-2026",
    "revision": 1,
    "model": "qwen3-8b-q4",
    "mode": "harness",
    "tool_budget": 8,
}

REVIEW_RESULT: dict[str, Any] = {
    "schema_version": 1,
    "review_id": "0b6f7d2e-3c1a-4f5b-9e8d-7a6b5c4d3e2f",
    "change_set_id": "bill-484-2026",
    "revision": 1,
    "model": "qwen3-8b-q4",
    "mode": "harness",
    "findings": [FINDING],
    "affected": ["md/cf/art-101/alin-1", "md/cf/art-102/alin-14"],
    "risk_score": 36,
    "grounding": {"retrieved": 37, "cited": 9, "rejected": 1, "dropped": 0},
    "usage": {"tokens_in": 18450, "tokens_out": 1210, "tool_calls": 11, "seconds": 74.2},
    "hardware": "Ryzen 7 7700, RTX 4070 12 GB, 32 GB RAM",
    "finished_at": "2026-12-20T10:15:00+02:00",
}

GOLDEN_CASE: dict[str, Any] = {
    "id": "cp-326-penalty-cut",
    "task": "affected_provisions",
    "change_set": CHANGE_SET,
    "expected": {
        "affected": ["md/cp/art-16/alin-3", "md/cp/art-60/alin-1"],
        "findings": [{"kind": "category_change", "target": "md/cp/art-326/alin-1"}],
    },
    "derived_from": "reference graph + art. 16 rule",
    "checked_by": None,
}

RUN_RESULT_LINE: dict[str, Any] = {
    "case_id": "cp-326-penalty-cut",
    "model": "qwen3-8b-q4",
    "mode": "harness",
    "result": REVIEW_RESULT,
    "scores": {"recall": 0.8, "precision": 0.67, "invalid_citations": 0},
}

REGISTRY_YAML = """\
models:
  - id: qwen3-8b-q4                 # our name, used everywhere
    endpoint: http://localhost:1234/v1
    model: qwen/qwen3-8b            # name the server expects
    tool_calling: native            # native (OpenAI tools) | structured (prompted JSON actions)
    context: 32768
    temperature: 0.1
    notes: Q4_K_M, LM Studio
hardware: "fill in: CPU, GPU, VRAM, RAM"
"""


@pytest.fixture
def copy_of():
    """Deep copy of an example so a test can mutate it."""
    import copy

    return copy.deepcopy
