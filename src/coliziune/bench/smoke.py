"""Build the small, historical fixture benchmark without a language model."""

import json
import re
from datetime import date
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from coliziune.contracts import (
    AmendmentOp,
    ChangeSet,
    Expected,
    ExpectedFinding,
    GoldenCase,
    manual_change_set_id,
    provision_id,
)


def build_smoke(root: Path) -> list[GoldenCase]:
    fixtures = root / "tests/fixtures"
    sql = (fixtures / "corpus/cp-sample.sql").read_text(encoding="utf-8")
    template = ChangeSet.model_validate_json(
        (fixtures / "changesets/manual-cp-326-penalty-cut.json").read_text(encoding="utf-8")
    )
    target = str(provision_id("cp", art=326, alin=1))
    # Read the original text and graph edges from the frozen SQL fixture, not run_checks output.
    match = re.search(rf"\('{re.escape(target)}', '2009-04-14', null, '((?:''|[^'])*)'", sql)
    if match is None:
        raise ValueError("historical art. 326 alin. (1) is missing from the corpus fixture")
    original = match[1].replace("''", "'")
    if original.count("pînă la 3 ani") != 1:
        raise ValueError("expected exactly one historical maximum of three years")
    graph = sql.split("insert into reference", 1)[1]
    affected = sorted(set(re.findall(rf"\('([^']+)', '2009-04-14', '{re.escape(target)}',", graph)))
    if not affected:
        raise ValueError("historical reference graph has no incoming edge")

    def penalty_change(years: int, label: str) -> ChangeSet:
        op = AmendmentOp(
            target=target,
            op="replace",
            text=original.replace("pînă la 3 ani", f"pînă la {years} ani"),
            confidence="rule",
        )
        return ChangeSet.model_validate(
            {
                **template.model_dump(),
                "id": manual_change_set_id(uuid5(NAMESPACE_URL, f"coliziune/smoke/{label}")),
                "base_date": date(2009, 4, 14),
                "title": f"Art. 326 alin. (1): {years} ani (test)",
                "purpose": None,
                "ops": [op],
            }
        )

    broken = ChangeSet.model_validate_json(
        (fixtures / "changesets/manual-cp-broken-reference.json").read_text(encoding="utf-8")
    )
    broken = broken.model_copy(update={"base_date": date(2009, 4, 14)})
    return [
        GoldenCase(
            id="smoke-cp326-affected",
            task="affected_provisions",
            change_set=penalty_change(5, "affected"),
            expected=Expected(affected=affected),
            derived_from="cp-sample.sql: incoming reference edges",
        ),
        GoldenCase(
            id="smoke-cp326-broken",
            task="broken_reference",
            change_set=broken,
            expected=Expected(
                findings=[ExpectedFinding(kind="broken_reference", target=broken.ops[0].target)]
            ),
            derived_from="manual-cp-broken-reference.json + cp-sample.sql: absent art. 326 alin. (7)",
        ),
        GoldenCase(
            id="smoke-cp326-category",
            task="category_change",
            change_set=penalty_change(6, "category"),
            expected=Expected(findings=[ExpectedFinding(kind="category_change", target=target)]),
            derived_from="cp-sample.sql: art. 326 alin. (1), art. 16 alin. (3)-(4), 3 to 6 years",
        ),
        GoldenCase(
            id="smoke-cp326-limitation",
            task="limitation_change",
            change_set=penalty_change(2, "limitation"),
            expected=Expected(findings=[ExpectedFinding(kind="limitation_change", target=target)]),
            derived_from="cp-sample.sql: art. 16 alin. (2)-(3), art. 60 alin. (1) lit. a)-b), 3 to 2 years",
        ),
        GoldenCase(
            id="smoke-cp326-no-category",
            task="category_change",
            change_set=penalty_change(4, "control"),
            expected=Expected(),
            derived_from="cp-sample.sql: art. 16 alin. (3), 3 to 4 years, same category",
        ),
    ]


def main() -> None:
    root = Path.cwd()
    cases = build_smoke(root)
    output = root / "bench/golden/smoke.jsonl"
    output.write_text(
        "".join(json.dumps(case.model_dump(mode="json"), ensure_ascii=False) + "\n" for case in cases),
        encoding="utf-8",
        newline="\n",
    )


if __name__ == "__main__":
    main()
