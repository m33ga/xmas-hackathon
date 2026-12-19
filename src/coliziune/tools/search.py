"""`search_text` (contract 5): full-text search over the provisions in force."""

from datetime import date

from coliziune.contracts import SearchHit, validate_act_id
from coliziune.tools.store import Store, inherited_heading
from coliziune.tools.text import SNIPPET_RADIUS, window

DEFAULT_LIMIT = 10


def search_text(
    store: Store, query: str, act: str | None = None, as_of: date | None = None, limit: int = DEFAULT_LIMIT
) -> list[SearchHit]:
    """Provisions in force on `as_of` (default: today) whose text or heading matches `query`, best first.

    `act` limits the search to one act, for example `cp`. A query with no searchable word finds nothing.
    """
    if limit < 1:
        raise ValueError(f"limit must be at least 1, got {limit}")
    if act is not None:
        validate_act_id(act)
    day = as_of or date.today()

    hits = []
    for match in store.search_text(query, day, act, limit):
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
