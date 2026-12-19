"""Match rate: the consolidated code against independent snapshots (docs/data-pipeline.md, "Check").

The snapshots are the old State Register's consolidated texts (lex.justice.md, archived) as kept in
`lexifina/moldova-law`: one git commit per version of `law/2002/985/text.md`, dated by its `In-force`
trailer. They are used only to check, never as a source.

A snapshot is read like the base text: its editorial notes (`[Art.91 al.(1) modificat prin ...]`) are
dropped, structural headings end articles, and its superscripts, which it prints flat (`Articolul 1341`
for art. 134¹, `(11)` for alin. (1¹)), are decoded against the provision ids the corpus knows. Each unit
is then compared with the corpus version in force on the snapshot's date, both normalised (ș/ț comma
below, î/â folded, whitespace).
"""

import re
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import psycopg

from coliziune.corpus.parse import parse_code
from coliziune.corpus.text import normalise
from coliziune.extract import Line

SNAPSHOT_FILE = "law/2002/985/text.md"
_SUP = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_ARTICLE_RE = re.compile(r"^Articolul\s+(\d+)\s*\.\s*(.*)$")
_REPEALED_RE = re.compile(r"^Articolul\s+\d+\s*-\s*(?:exclus|abrogat)", re.IGNORECASE)
_ALIN_RE = re.compile(r"^\((\d+)\)(\s*.*)$")
_STRUCTURE_RE = re.compile(r"^(?:PARTEA|TITLUL|Capitolul|Sec[țţ]iunea)\b|^[A-ZĂÎÂȘŞȚŢ ,-]{6,}$")
_FOLD = str.maketrans({"â": "î", "Â": "Î"})


@dataclass(frozen=True, slots=True)
class Snapshot:
    commit: str
    in_force: date
    text: str


@dataclass
class Comparison:
    in_force: date
    compared: int = 0
    identical: int = 0
    different: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    """In the snapshot, not in force in the corpus on that day."""
    extra: list[str] = field(default_factory=list)
    """In force in the corpus on that day, not in the snapshot."""

    @property
    def rate(self) -> float:
        return self.identical / self.compared if self.compared else 0.0


def snapshots(repo: Path, path: str = SNAPSHOT_FILE) -> list[Snapshot]:
    """Every version of `path` in the snapshot repository, oldest first."""
    log = _git(
        repo, "log", "--reverse", "--format=%H|%(trailers:key=In-force,valueonly,separator=)", "--", path
    )
    out = []
    for line in log.splitlines():
        commit, _, day = line.partition("|")
        if day.strip():
            out.append(
                Snapshot(commit, date.fromisoformat(day.strip()), _git(repo, "show", f"{commit}:{path}"))
            )
    return out


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True, encoding="utf-8"
    ).stdout


def snapshot_units(text: str, act: str, known: set[str]) -> dict[str, str]:
    """Provision id -> full text, from a snapshot, with flat superscripts decoded against `known` ids."""
    rows: list[Line] = []
    article = ""
    started = False
    caption_pending = False
    for raw in text.splitlines():
        line = normalise(raw)
        if not line or line.startswith("["):
            continue
        if caption_pending:  # `Articolul 1061.` with its caption on the next line
            caption_pending = False
            if not line.startswith("(") and not _ARTICLE_RE.match(line):
                rows[-1] = Line(1, 1, 0.0, f"{rows[-1].text} {line}", True, 8.5)
                continue
        if _REPEALED_RE.match(line):
            rows.append(Line(1, 1, 0.0, "PARTEA", True, 8.5))  # closes the previous article
            continue
        if match := _ARTICLE_RE.match(line):
            article = _decode(f"md/{act}", "art", match.group(1), known)
            line = f"Articolul {_printed(article)}. {match.group(2)}".rstrip()
            rows.append(Line(1, 1, 0.0, line, True, 8.5))
            started, caption_pending = True, not match.group(2)
            continue
        if not started:
            continue
        if _STRUCTURE_RE.match(line):
            rows.append(Line(1, 1, 0.0, line, True, 8.5))
            continue
        if (match := _ALIN_RE.match(line)) and article:
            value = _decode(f"md/{act}/art-{article}", "alin", match.group(1), known)
            line = f"({_printed(value)}){match.group(2)}"
        rows.append(Line(1, 1, 0.0, line, False, 8.5))
    return {p.id: p.text for p in parse_code(rows, act).provisions}


def _decode(parent: str, kind: str, digits: str, known: set[str]) -> str:
    """`1341` -> `134-1` when the corpus knows art. 134¹ and no art. 1341; digits as they are otherwise."""
    if f"{parent}/{kind}-{digits}" in known or len(digits) == 1:
        return digits
    for cut in range(len(digits) - 1, 0, -1):
        base, sup = digits[:cut], digits[cut:]
        if sup[0] != "0" and f"{parent}/{kind}-{base}-{sup}" in known:
            return f"{base}-{sup}"
    return digits


def _printed(value: str) -> str:
    base, _, sup = value.partition("-")
    return base + sup.translate(_SUP)


def comparable(text: str) -> str:
    return " ".join(normalise(text).translate(_FOLD).split())


def in_force_on(conn: psycopg.Connection, act: str, day: date) -> dict[str, str]:
    rows = conn.execute(
        "select v.provision_id, v.text from provision_version v join provision p on p.id = v.provision_id"
        " where p.act_id = %s and v.valid_from <= %s and (v.valid_to is null or v.valid_to > %s)"
        " and v.text <> ''",
        (act, day, day),
    ).fetchall()
    return dict(rows)


def compare(snapshot: dict[str, str], corpus: dict[str, str], day: date) -> Comparison:
    result = Comparison(day)
    for pid, text in snapshot.items():
        ours = corpus.get(pid)
        if ours is None:
            result.missing.append(pid)
            continue
        result.compared += 1
        if comparable(ours) == comparable(text):
            result.identical += 1
        else:
            result.different.append(pid)
    result.extra = sorted(set(corpus) - set(snapshot))
    return result


def verify(conn: psycopg.Connection, act: str, repo: Path) -> list[Comparison]:
    known = {row[0] for row in conn.execute("select id from provision where act_id = %s", (act,)).fetchall()}
    results = []
    for snap in snapshots(repo):
        units = snapshot_units(snap.text, act, known)
        results.append(compare(units, in_force_on(conn, act, snap.in_force), snap.in_force))
    return results


def report(results: Iterable[Comparison], act_title: str) -> str:
    rows = list(results)
    lines = [
        f"# Match rate: {act_title} rebuilt from the Monitorul Oficial",
        "",
        "Each archived consolidated text of the old State Register (lex.justice.md, kept in",
        "`lexifina/moldova-law`) is compared, unit by unit, with the corpus version in force on the same"
        " day.",
        "Texts are compared after normalisation: ș and ț with comma below, î and â folded, whitespace.",
        "Generated by `coliziune corpus verify`.",
        "",
        "| Snapshot in force on | Units compared | Identical | Match rate | Different | Missing in corpus"
        " | Only in corpus |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        lines.append(
            f"| {r.in_force.isoformat()} | {r.compared} | {r.identical} | {r.rate:.1%} | {len(r.different)} |"
            f" {len(r.missing)} | {len(r.extra)} |"
        )
    if rows:
        last = rows[-1]
        lines += ["", f"## Latest snapshot ({last.in_force.isoformat()}): first differences", ""]
        lines += [f"- `{pid}`" for pid in last.different[:40]] or ["- none"]
        lines += ["", "Missing in the corpus (first 40):", ""]
        lines += [f"- `{pid}`" for pid in last.missing[:40]] or ["- none"]
    return "\n".join(lines) + "\n"
