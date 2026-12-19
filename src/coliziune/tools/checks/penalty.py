"""Maximum penalty of a Criminal Code sanction, read from the text of one provision.

The sanction is the part after "se pedepsește" or "se pedepsesc". Only the penalty for a natural person
counts: the part for a legal person (", iar persoana juridică se pedepsește ...") is cut off.
Nothing is guessed: a prison term in a form we do not recognise gives None.
"""

import re
from dataclasses import dataclass

_NORMALISE = str.maketrans({"ş": "ș", "ţ": "ț", "Ş": "Ș", "Ţ": "Ț"})
_SPACES_RE = re.compile(r"\s+")

_SANCTION_RE = re.compile(r"\bse pedeps(?:ește|esc)\b")
_LEGAL_PERSON = "persoana juridică"
_PRISON_WORD_RE = re.compile(r"\bînchisoare\b")
_DURATION_UNIT = r"(?:de )?(?:ani|an|luni|lună)"
_UP_TO = r"p[âî]nă"  # "până", or the older spelling "pînă" used by the 2009 republication
_PRISON_RE = re.compile(
    r"\bînchisoare (?:pe un termen )?"
    rf"(?:de la \d+(?: {_DURATION_UNIT})? la|de {_UP_TO} la) "
    r"(?P<number>\d+) (?:de )?(?P<unit>ani|an|luni|lună)\b"
)
_LIFE_RE = re.compile(r"\bdetențiune pe viață\b")
_NON_CUSTODIAL_RE = re.compile(r"\bamendă\b|\bmuncă neremunerată\b")

MONTHS_PER_YEAR = 12


@dataclass(frozen=True, slots=True)
class Penalty:
    """The most severe penalty a sanction allows for a natural person."""

    max_prison_months: int | None
    """Upper limit of the prison term; None when the sanction has no prison term."""
    life: bool = False
    """True when the sanction allows life imprisonment ("detențiune pe viață")."""

    @property
    def custodial(self) -> bool:
        """True when the sanction allows prison or life imprisonment."""
        return self.life or self.max_prison_months is not None


def max_penalty(text: str) -> Penalty | None:
    """The maximum penalty in the sanction of `text`, or None when there is no sanction we can read.

    `"... se pedepsește cu amendă ... sau cu închisoare de până la 5 ani."` gives `Penalty(60)`.
    """
    sanction = _sanction_part(text)
    if sanction is None:
        return None

    terms = list(_PRISON_RE.finditer(sanction))
    if len(terms) != len(_PRISON_WORD_RE.findall(sanction)):
        return None  # a prison term in a form we do not recognise

    life = _LIFE_RE.search(sanction) is not None
    if terms or life:
        months = max((_months(term) for term in terms), default=None)
        return Penalty(max_prison_months=months, life=life)

    if _NON_CUSTODIAL_RE.search(sanction):
        return Penalty(max_prison_months=None)
    return None


def _sanction_part(text: str) -> str | None:
    """The sanction for a natural person, normalised: lower case, comma-below letters, single spaces."""
    clean = _SPACES_RE.sub(" ", text.translate(_NORMALISE)).lower()
    match = _SANCTION_RE.search(clean)
    if match is None:
        return None
    if clean[: match.start()].rstrip().endswith(_LEGAL_PERSON):
        return None  # the sanction applies only to a legal person
    sanction = clean[match.end() :]
    return sanction.split(_LEGAL_PERSON, 1)[0]


def _months(term: re.Match[str]) -> int:
    number = int(term["number"])
    if term["unit"] in ("ani", "an"):
        return number * MONTHS_PER_YEAR
    return number
