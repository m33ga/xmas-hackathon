"""Reading and writing golden sets (contract 10), and the fixed dev/test split."""

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Literal

from coliziune.contracts import GoldenCase

Split = Literal["dev", "test"]
SplitChoice = Literal["dev", "test", "all"]

DEV_SHARE = 5
"""One case in DEV_SHARE goes to `dev`, by the hash of its id; the rest is `test`."""


def split_of(case_id: str) -> Split:
    """`dev` or `test`, fixed by the SHA-256 of the case id, whatever the order or the other cases."""
    return "dev" if int(hashlib.sha256(case_id.encode("utf-8")).hexdigest(), 16) % DEV_SHARE == 0 else "test"


def load_golden(path: Path) -> list[GoldenCase]:
    """Every case of a `.jsonl` golden set, in order. Raises ValueError on a bad line or a repeated id."""
    cases: list[GoldenCase] = []
    seen: set[str] = set()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            case = GoldenCase.model_validate_json(line)
        except ValueError as error:
            raise ValueError(f"{path}:{number}: not a golden case ({error})") from error
        if case.id in seen:
            raise ValueError(f"{path}:{number}: case id {case.id!r} appears twice")
        seen.add(case.id)
        cases.append(case)
    return cases


def select(cases: Iterable[GoldenCase], split: SplitChoice) -> list[GoldenCase]:
    return [case for case in cases if split == "all" or split_of(case.id) == split]


def subset(cases: Iterable[GoldenCase], with_findings: int, clean: int) -> list[GoldenCase]:
    """The first `with_findings` cases that expect findings and the first `clean` clean cases, in the order
    of the SHA-256 of their ids: a rule fixed before any run, blind to results, for a run on a time budget."""
    ordered = sorted(cases, key=lambda case: hashlib.sha256(case.id.encode("utf-8")).hexdigest())
    found = [case for case in ordered if case.expected.findings][:with_findings]
    empty = [case for case in ordered if not case.expected.findings][:clean]
    return sorted(found + empty, key=lambda case: case.id)


def write_golden(path: Path, cases: Iterable[GoldenCase]) -> None:
    """One case per line, keys in contract order, UTF-8 without escapes, so diffs stay readable."""
    lines = [json.dumps(case.model_dump(mode="json"), ensure_ascii=False) for case in cases]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def write_split(path: Path, cases: Iterable[GoldenCase]) -> None:
    """The split as a committed file (`{case id}\\t{split}`), so a change of the rule shows in review."""
    lines = [f"{case.id}\t{split_of(case.id)}" for case in cases]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def golden_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
