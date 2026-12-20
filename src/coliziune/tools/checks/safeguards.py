"""Removed safeguards check (contract 6): new text that drops wording which limits criminal liability.

The check compares a modified unit's text in force with its new text and counts, in each, the phrases of
`SAFEGUARDS`: the mental element of an offence, a judge's control, a person's rights, words that narrow
a rule, the thresholds an offence needs, the exclusions from a benefit or a measure, and the conditions a
benefit depends on (such as a low risk of reoffending before an early release). A phrase that occurs
fewer times after the change is a finding. The list is fixed and short on purpose: these findings are
facts, not guesses about meaning. Phrases are matched in folded text (no diacritics, â read as î), so the
old and new spellings both match.

A repealed unit loses all its text, so only the safeguards whose loss widens a rule count there
(`on_repeal`): repealing an exclusion or a condition extends the benefit it limited, while repealing an
offence that required intent narrows criminal liability instead.
"""

import re
from dataclasses import dataclass

from coliziune.contracts import Finding, ProvisionVersion, Severity
from coliziune.tools import fulltext


@dataclass(frozen=True, slots=True)
class Safeguard:
    """One kind of safeguard and the phrases that express it."""

    name: str
    """How the finding names it, in Romanian."""
    why: str
    """What it protects, in Romanian, for the explanation."""
    severity: Severity
    patterns: tuple[re.Pattern[str], ...]
    on_repeal: bool = False
    """True when repealing a unit that holds the safeguard removes it too (see the module docstring)."""


def _phrases(*patterns: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(rf"\b{pattern}\b") for pattern in patterns)


SAFEGUARDS: tuple[Safeguard, ...] = (
    Safeguard(
        "forma vinovăției",
        "limitează răspunderea penală la faptele săvârșite cu această formă de vinovăție sau cu acest scop",
        "high",
        _phrases(r"cu intentie", r"intentionat\w*", r"din imprudenta", r"cu buna stiinta", r"in scopul"),
    ),
    Safeguard(
        "controlul judecătorului",
        "cere ca o măsură să fie autorizată sau dispusă de un judecător",
        "high",
        _phrases(
            r"autorizarea (?:judecatorului|instantei)\w*",
            r"hotarir\w* (?:definitiv\w* )?a instantei\w*",
            r"mandat\w* judecatoresc\w*",
            r"judecator\w* de instructie",
        ),
    ),
    Safeguard(
        "un drept al persoanei",
        "recunoaște un drept persoanei",
        "high",
        _phrases(r"(?:are|au) dreptul"),
    ),
    Safeguard(
        "o limitare a regulii",
        "restrânge cazurile în care regula se aplică",
        "medium",
        _phrases(r"numai", r"doar", r"exclusiv", r"cu exceptia"),
    ),
    Safeguard(
        "un prag al faptei",
        "cere ca fapta să atingă o anumită gravitate",
        "medium",
        _phrases(
            r"in proportii (?:deosebit de )?mari",
            r"in proportii considerabil\w*",
            r"daune? (?:considerabil|esential)\w*",
        ),
    ),
    Safeguard(
        "o excludere de la aplicare",
        "exclude anumite persoane sau fapte de la un beneficiu ori de la aplicarea unei reguli",
        "high",
        _phrases(r"nu se aplica", r"nu (?:poate|pot) fi aplicat\w*", r"nu (?:poate|pot) beneficia"),
        on_repeal=True,
    ),
    Safeguard(
        "o condiție de acordare",
        "condiționează un beneficiu (liberare, reducere sau comutare a pedepsei) de o evaluare a persoanei",
        "high",
        _phrases(
            r"cu conditia",
            r"risc\w* (?:scazut|redus) de recidiva",
            r"lipsei riscului de recidiva",
            r"expert\w* psiholog\w*",
        ),
        on_repeal=True,
    ),
)


def removed_safeguards(before: ProvisionVersion, after: str) -> list[Finding]:
    """A finding for each safeguard phrase that occurs fewer times in `after` than in `before`."""
    old, new = fulltext.fold(before.text), fulltext.fold(after)
    findings: list[Finding] = []
    for safeguard in SAFEGUARDS:
        removed: list[str] = []
        for pattern in safeguard.patterns:
            matches = list(pattern.finditer(old))
            if len(matches) > len(pattern.findall(new)):
                start, end = matches[0].span()
                removed.append(before.text[start:end])  # folding keeps positions
        if removed:
            findings.append(_finding(before, safeguard, removed))
    return findings


def repealed_safeguards(before: ProvisionVersion) -> list[Finding]:
    """A finding for each `on_repeal` safeguard the repealed unit `before` holds."""
    old = fulltext.fold(before.text)
    findings: list[Finding] = []
    for safeguard in SAFEGUARDS:
        if not safeguard.on_repeal:
            continue
        found = [match.span() for pattern in safeguard.patterns if (match := pattern.search(old))]
        if found:
            phrases = [before.text[start:end] for start, end in found]  # folding keeps positions
            findings.append(_finding(before, safeguard, phrases, repealed=True))
    return findings


def _finding(
    before: ProvisionVersion, safeguard: Safeguard, removed: list[str], *, repealed: bool = False
) -> Finding:
    words = ", ".join(f"„{phrase}”" for phrase in removed)
    lead = "Unitatea abrogată conține" if repealed else "Textul nou nu mai conține"
    return Finding(
        kind="removed_safeguard",
        severity=safeguard.severity,
        title=f"Se elimină {safeguard.name}",
        explanation=(
            f"{lead} {words}, formulare care {safeguard.why}. Verificați dacă eliminarea este intenționată."
        ),
        target=before.provision_id,
        citations=[before.version_id],
        source="check",
    )
