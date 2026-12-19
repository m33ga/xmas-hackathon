"""Full-text matching for the in-memory store, a stand-in for Postgres full-text search.

Postgres searches with `ro_unaccent` (Romanian stemming plus `unaccent`) over `ro_fold` text, as defined
in `db/migrations/0001_init.sql`. Here words are folded the same way (â written as î, then diacritics
removed, so "pînă" and "până" match), and a crude stem stands in for the Romanian stemmer: two words
match when their first `STEM_LENGTH` letters agree once a common ending is cut.
"""

import re
import unicodedata
from dataclasses import dataclass

WORD_RE = re.compile(r"[\w\u0300-\u036f]+")
"""A word, with any combining diacritics inside it: text in decomposed Unicode (NFD) writes "ă" as "a"
plus a combining breve, and `\\w` alone would split the word there."""
STEM_LENGTH = 6
MIN_STEM_LENGTH = 3
MIN_WORD_LENGTH = 3
ENDINGS = (
    "ilor",
    "elor",
    "ului",
    "iile",
    "ele",
    "ile",
    "lor",
    "ea",
    "ei",
    "ii",
    "le",
    "ul",
    "a",
    "e",
    "i",
    "u",
)
"""Common Romanian inflection endings, folded, longest first."""
STOP_WORDS = frozenset(
    {"ale", "alin", "art", "care", "cea", "cei", "cel", "cele", "din", "este", "fie", "lit"}
    | {"lor", "lui", "pct", "pentru", "prin", "sau", "sint", "sunt", "unei", "unor", "unui"}
)
"""Common words left out of queries, in folded form."""

DEFINITION_HINT_RE = re.compile(r"\bse (?:inteleg|intelege|considera)\b")
"""In folded text: the verbs Moldovan codes define terms with ("Prin X se înțelege", "X se consideră")."""


def fold(word: str) -> str:
    """Lower case, â written as î (like `ro_fold`), then diacritics removed (like `unaccent`).

    The text is composed (NFC) first, so a decomposed "â" is folded like a composed one.
    """
    lowered = unicodedata.normalize("NFC", word).lower().replace("â", "î")
    decomposed = unicodedata.normalize("NFKD", lowered)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def stem(word: str) -> str:
    """The folded word without a common inflection ending, cut to `STEM_LENGTH` letters.

    "gravă", "grave" and "gravei" all give "grav"; "legea" and "legilor" give "leg". Endings are only cut
    while `MIN_STEM_LENGTH` letters remain. Changes inside the word ("pedeapsă", "pedepsei") still differ.
    """
    folded = fold(word)
    for ending in ENDINGS:
        if folded.endswith(ending) and len(folded) - len(ending) >= MIN_STEM_LENGTH:
            folded = folded[: -len(ending)]
            break
    return folded[:STEM_LENGTH]


def query_stems(query: str) -> set[str]:
    """The stems a query searches for: words of at least `MIN_WORD_LENGTH` letters that are not stop words."""
    words = (word for word in WORD_RE.findall(query) if len(fold(word)) >= MIN_WORD_LENGTH)
    return {stem(word) for word in words if fold(word) not in STOP_WORDS}


@dataclass(frozen=True, slots=True)
class Match:
    """How well one text matches a query."""

    words: int
    """Distinct query words found in the heading or the text."""
    occurrences: int
    """Times query words occur in the heading and the text."""
    start: int
    """Where the first query word starts in the text; -1 when only the heading matched."""
    end: int

    @property
    def score(self) -> float:
        """Distinct words found first, then how often they occur: 2 words always beat 1."""
        return self.words + self.occurrences / (self.occurrences + 1)


def find(stems: set[str], heading: str | None, text: str) -> Match | None:
    """How `heading` and `text` match the query stems, or None when no query word occurs."""
    found: set[str] = set()
    occurrences = 0
    first: tuple[int, int] = (-1, -1)
    for word in WORD_RE.finditer(text):
        word_stem = stem(word.group())
        if word_stem not in stems:
            continue
        found.add(word_stem)
        occurrences += 1
        if first[0] < 0:
            first = word.span()
    for word in WORD_RE.findall(heading or ""):
        word_stem = stem(word)
        if word_stem in stems:
            found.add(word_stem)
            occurrences += 1
    if not found:
        return None
    return Match(words=len(found), occurrences=occurrences, start=first[0], end=first[1])
