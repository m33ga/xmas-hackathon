"""`who_cites` (contract 5): which provisions in force cite a provision, and where."""

from datetime import date

from coliziune.contracts import CitingHit, ProvisionId
from coliziune.tools.errors import ProvisionNotFound
from coliziune.tools.store import Store, document_order, enclosing_ids
from coliziune.tools.text import SNIPPET_RADIUS, window

DEFAULT_LIMIT = 20


def who_cites(
    store: Store, provision_id: str, as_of: date | None = None, limit: int = DEFAULT_LIMIT
) -> list[CitingHit]:
    """Provisions in force on `as_of` (default: today) that cite the provision, a unit around it or a
    unit inside it, in the order of the law, at most `limit` of them.

    The provision itself may be new, like the target of an insert: then the citations of the units
    around it still count. Only an id with nothing around it in the corpus is not found.
    """
    if limit < 1:
        raise ValueError(f"limit must be at least 1, got {limit}")
    canonical = str(ProvisionId.parse(provision_id))
    day = as_of or date.today()
    if all(store.provision(pid) is None for pid in enclosing_ids(canonical)):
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
    if at < 0:
        return window(text, 0, SNIPPET_RADIUS)
    return window(text, at, at + len(citation))
