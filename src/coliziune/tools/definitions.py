"""`get_definitions` (contract 5): the provisions that define a term.

Moldovan codes define terms in two ways: "Prin X se înțelege ..." (Criminal Code art. 119-134, but also
elsewhere) and "X se consideră ..." (art. 16). A provision defines the term when one of these forms names
it, comparing words by their stem, so "persoană publică" also finds "persoanei publice". When an article
and one of its units both match, only the unit is kept: it is the more precise answer. Terms with fewer
other words come first.
"""

import re
from datetime import date

from coliziune.contracts import DefinitionHit, validate_act_id
from coliziune.tools import fulltext
from coliziune.tools.store import Store
from coliziune.tools.text import window

_DEFINED_BY_PRIN_RE = re.compile(r"\bprin (?P<term>[^.;:]{1,160}?) se inteleg(?:e)?\b")
_DEFINED_BY_CONSIDERA_RE = re.compile(
    r"(?P<term>[^.;:()]{1,160}?) se considera\b|\bse considera (?P<after>[^.;:]{1,160})"
)
DEFAULT_LIMIT = 10


def get_definitions(
    store: Store, term: str, act: str | None = None, as_of: date | None = None, limit: int = DEFAULT_LIMIT
) -> list[DefinitionHit]:
    """Provisions in force on `as_of` (default: today) that define `term`, in the order of the law."""
    if limit < 1:
        raise ValueError(f"limit must be at least 1, got {limit}")
    if act is not None:
        validate_act_id(act)
    stems = _stems(term)
    if not stems:
        return []

    found: list[tuple[int, DefinitionHit]] = []
    for version in store.definition_candidates(as_of or date.today(), act):
        match = defines(stems, version.text)
        if match is None:
            continue
        span, extra = match
        hit = DefinitionHit(
            id=version.provision_id, version=version.version_id, snippet=window(version.text, *span)
        )
        found.append((extra, hit))
    ids = [hit.id for _, hit in found]
    precise = [
        (extra, hit) for extra, hit in found if not any(other.startswith(hit.id + "/") for other in ids)
    ]
    precise.sort(key=lambda item: item[0])  # stable: the closest terms first, then the order of the law
    return [hit for _, hit in precise[:limit]]


def defines(stems: set[str], text: str) -> tuple[tuple[int, int], int] | None:
    """Where `text` defines a term with all these word stems, and how many other words that term has.

    "infracțiuni grave" is defined in art. 16 alin. (4) with no other word, and also matches "infracțiuni
    mai puțin grave" with two: the caller puts the closest definitions first. Positions are in `text`.
    """
    folded = fulltext.fold(text)  # folding keeps one character per character of Romanian text
    best: tuple[tuple[int, int], int] | None = None
    for pattern in (_DEFINED_BY_PRIN_RE, _DEFINED_BY_CONSIDERA_RE):
        for match in pattern.finditer(folded):
            named = _stems(match.group("term") or match.group("after") or "")
            if stems <= named and (best is None or len(named - stems) < best[1]):
                best = (match.span(), len(named - stems))
    return best


def _stems(text: str) -> set[str]:
    return {fulltext.stem(word) for word in fulltext.WORD_RE.findall(text) if len(fulltext.fold(word)) >= 2}
