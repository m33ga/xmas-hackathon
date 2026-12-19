"""`search_text` and `search_semantic` (contract 5): search over the provisions in force."""

from datetime import date

from coliziune.contracts import SearchHit, validate_act_id
from coliziune.tools.store import Store, TextMatch, inherited_heading
from coliziune.tools.text import SNIPPET_RADIUS, window

DEFAULT_LIMIT = 10


def search_text(
    store: Store, query: str, act: str | None = None, as_of: date | None = None, limit: int = DEFAULT_LIMIT
) -> list[SearchHit]:
    """Provisions in force on `as_of` (default: today) whose text or heading matches `query`, best first.

    `act` limits the search to one act, for example `cp`. A query with no searchable word finds nothing.
    """
    _check(act, limit)
    return _hits(store, store.search_text(query, as_of or date.today(), act, limit))


def search_semantic(
    store: Store, query: str, act: str | None = None, as_of: date | None = None, limit: int = DEFAULT_LIMIT
) -> list[SearchHit]:
    """Provisions in force on `as_of` (default: today) closest in meaning to `query`, most similar first.

    Finds provisions that say the same thing in other words. `act` limits the search to one act.
    """
    _check(act, limit)
    return _hits(store, store.search_semantic(query, as_of or date.today(), act, limit))


def _check(act: str | None, limit: int) -> None:
    if limit < 1:
        raise ValueError(f"limit must be at least 1, got {limit}")
    if act is not None:
        validate_act_id(act)


def _hits(store: Store, matches: list[TextMatch]) -> list[SearchHit]:
    """Search hits with heading, version id and a snippet around the match (or the start of the text)."""
    hits = []
    for match in matches:
        version = match.version
        provision = store.provision(version.provision_id)
        start, end = (match.start, match.end) if match.start >= 0 else (0, SNIPPET_RADIUS)
        hits.append(
            SearchHit(
                id=version.provision_id,
                version=version.version_id,
                heading=inherited_heading(store, provision) if provision else None,
                snippet=window(version.text, start, end),
                score=round(match.score, 4),
            )
        )
    return hits
