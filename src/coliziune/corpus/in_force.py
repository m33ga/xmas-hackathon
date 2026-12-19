"""When an amending law takes effect, from its own final article.

Art. 76 of the Constitution: a law takes effect on its publication in the Monitorul Oficial, or on a later
day it sets. The forms read here:

- `intră în vigoare la data publicării` -> the publication date;
- `intră în vigoare la (data de) 1 ianuarie 2013` -> that date;
- `intră în vigoare (la expirarea|după expirarea|după|în termen de) 3 luni|90 de zile (de la data publicării)`
  -> the publication date plus that time.

A law may set other days for some of its articles ("cu excepția art. I pct. 5, care ..."); those are not
read yet and are reported, so a replay can say which dates are approximate.
"""

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta

from coliziune.sources.monitorul.pages import MONTHS

_CLAUSE_RE = re.compile(r"intr[ăa]\s+[îi]n\s+vigoare\s+(.{0,160})", re.IGNORECASE | re.DOTALL)
_DATE_RE = re.compile(r"(?:la\s+)?(?:data\s+de\s+)?(\d{1,2})\s+([a-zăâîșş]+)\s+(\d{4})", re.IGNORECASE)
_PERIOD_RE = re.compile(
    r"(?:la\s+expirarea|după\s+expirarea|după|în\s+termen\s+de)\s+(?:a\s+)?(\d+|o|una|un|două|trei|patru|șase|șase)"
    r"\s+(?:de\s+)?(luni|lună|zile|zi)",
    re.IGNORECASE,
)
_WORDS = {"o": 1, "una": 1, "un": 1, "două": 2, "trei": 3, "patru": 4, "șase": 6}
_EXCEPTION_RE = re.compile(r"cu\s+excep[țţ]ia", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class InForce:
    on: date
    basis: str
    """How the date was found: `publication`, `date`, `period`, or `default (publication)`."""
    exceptions: bool = False
    """The law sets other days for some of its parts, which are not applied separately."""


def in_force(text: str, published_on: date) -> InForce:
    clauses = list(_CLAUSE_RE.finditer(text.replace("\n", " ")))
    if not clauses:
        return InForce(published_on, "default (publication)")
    clause = clauses[-1].group(1)  # the final article is the last mention
    exceptions = bool(_EXCEPTION_RE.search(clause))
    head = clause[:120]
    if re.match(r"\s*la\s+data\s+publicării", head, re.IGNORECASE):
        return InForce(published_on, "publication", exceptions)
    if match := _PERIOD_RE.search(head):
        amount = match.group(1).lower()
        count = int(amount) if amount.isdigit() else _WORDS.get(amount, 0)
        unit = match.group(2).lower()
        if count:
            when = (
                _add_months(published_on, count)
                if unit.startswith("lun")
                else published_on + timedelta(count)
            )
            return InForce(when, "period", exceptions)
    if match := _DATE_RE.match(head.strip()):
        month = MONTHS.get(match.group(2).lower().replace("ş", "ș"))
        if month:
            try:
                return InForce(date(int(match.group(3)), month, int(match.group(1))), "date", exceptions)
            except ValueError:
                pass
    return InForce(published_on, "default (publication)", exceptions)


def _add_months(day: date, months: int) -> date:
    month = day.month - 1 + months
    year, month = day.year + month // 12, month % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))
