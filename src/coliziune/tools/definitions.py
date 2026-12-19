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


_TERM_BY_PRIN_RE = re.compile(r"\bprin (?P<term>[^.;:]{1,160}?) se inteleg(?:e)?\b")
_TERM_BY_CONSIDERA_RE = re.compile(r"(?P<term>[^.;:()]{1,160}?) se considera\b")
MAX_TERM_WORDS = 8
"""A longer defined phrase is a description, not a term the rest of the law can use by name."""


def defined_terms(text: str) -> list[str]:
    """The terms `text` defines, as written in it: "Prin persoană publică se înțelege" gives
    "persoană publică", "Infracțiuni ușoare se consideră" gives "Infracțiuni ușoare"."""
    folded = fulltext.fold(text)  # one character per character, so spans hold in `text`
    terms: list[str] = []
    for pattern in (_TERM_BY_PRIN_RE, _TERM_BY_CONSIDERA_RE):
        for match in pattern.finditer(folded):
            start, end = match.span("term")
            term = text[start:end].strip(" ,\n")
            words = fulltext.WORD_RE.findall(term)
            if words and len(words) <= MAX_TERM_WORDS and term[0].isalpha() and term not in terms:
                terms.append(term)
    return terms


def term_stems(term: str) -> list[str]:
    """The stems of every word of a term, in order: the form `uses_term` looks for."""
    return [fulltext.stem(word) for word in fulltext.WORD_RE.findall(term)]


def uses_term(text: str, stems: list[str]) -> bool:
    """True when `text` has the term's words in a row, in any form: "infracțiunii ușoare" uses
    "infracțiuni ușoare"."""
    words = term_stems(text)
    size = len(stems)
    return size > 0 and any(words[i : i + size] == stems for i in range(len(words) - size + 1))


def _stems(text: str) -> set[str]:
    return {fulltext.stem(word) for word in fulltext.WORD_RE.findall(text) if len(fulltext.fold(word)) >= 2}
