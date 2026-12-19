"""`who_cites` (contract 5): which provisions in force cite a provision, and where."""

from datetime import date

from coliziune.contracts import CitingHit, ProvisionId
from coliziune.tools.errors import ProvisionNotFound
from coliziune.tools.store import Store

DEFAULT_LIMIT = 20
SNIPPET_RADIUS = 120
"""Characters of the citing text kept on each side of the citation."""
ELLIPSIS = "..."


def who_cites(
    store: Store, provision_id: str, as_of: date | None = None, limit: int = DEFAULT_LIMIT
) -> list[CitingHit]:
    """Provisions in force on `as_of` (default: today) that cite the provision, a unit around it or a
    unit inside it, in the order of the law, at most `limit` of them."""
    if limit < 1:
        raise ValueError(f"limit must be at least 1, got {limit}")
    canonical = str(ProvisionId.parse(provision_id))
    day = as_of or date.today()
    if store.provision(canonical) is None:
        raise ProvisionNotFound(f"no provision {canonical} in the corpus")

    hits: dict[tuple[str, str], CitingHit] = {}
    for reference in store.references_around(canonical):
        version = store.version_at(reference.from_provision, day)
        if version is None or version.valid_from != reference.from_valid_from:
            continue  # the citing text is not the one in force on `day`
        key = (reference.from_provision, reference.citation)
        hits.setdefault(
            key,
            CitingHit(
                from_id=reference.from_provision,
                version=version.version_id,
                citation=reference.citation,
                snippet=snippet(version.text, reference.citation),
            ),
        )
    ordered = sorted(hits.values(), key=lambda hit: document_order(store, hit.from_id))
    return ordered[:limit]


def snippet(text: str, citation: str) -> str:
    """The part of `text` around `citation`, with "..." where it was cut.

    When the citation is not written in `text` as recorded, the start of `text` is shown.
    """
    at = text.find(citation)
    length = len(citation)
    if at < 0:
        at, length = 0, SNIPPET_RADIUS
    start = max(0, at - SNIPPET_RADIUS)
    end = min(len(text), at + length + SNIPPET_RADIUS)
    before = ELLIPSIS if start > 0 else ""
    after = ELLIPSIS if end < len(text) else ""
    return f"{before}{text[start:end]}{after}"


def document_order(store: Store, provision_id: str) -> tuple[str, tuple[int, ...]]:
    """Sort key that puts provisions in the order of the law: act, then the ordinals from the article down."""
    ordinals: list[int] = []
    act = ""
    current = store.provision(provision_id)
    while current is not None:
        ordinals.append(current.ordinal)
        act = current.act_id
        current = store.provision(current.parent_id) if current.parent_id else None
    return act, tuple(reversed(ordinals))
