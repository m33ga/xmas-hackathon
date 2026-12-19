"""Text similarity for the in-memory store, a stand-in for embedding search.

The real store will compare bge-m3 embeddings with pgvector. Here texts are compared by their letter
trigrams (cosine similarity of trigram counts) after the same folding as full-text search, so a query
still matches with typos, other word forms or no diacritics. It needs no model and gives a ranking that
differs from full-text search, as embeddings do.
"""

import math
import re
from collections import Counter
from functools import lru_cache

from coliziune.tools.fulltext import fold

_NOT_WORD_RE = re.compile(r"\W+")


@lru_cache(maxsize=4096)
def trigrams(text: str) -> Counter[str]:
    """Counts of the three-letter groups of the folded text, words padded with spaces."""
    flat = " " + _NOT_WORD_RE.sub(" ", fold(text)).strip() + " "
    return Counter(flat[i : i + 3] for i in range(len(flat) - 2))


def similarity(query: str, text: str) -> float:
    """Cosine similarity of the trigram counts of `query` and `text`, from 0 (nothing shared) to 1."""
    a, b = trigrams(query), trigrams(text)
    shared = sum(count * b[gram] for gram, count in a.items() if gram in b)
    if shared == 0:
        return 0.0
    norm = math.sqrt(sum(c * c for c in a.values())) * math.sqrt(sum(c * c for c in b.values()))
    return shared / norm
