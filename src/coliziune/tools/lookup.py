"""Lookup tools of contract 5 that read one provision: `get_provision`."""

from datetime import date

from coliziune.contracts import DEFAULT_MAX_CHARS, ProvisionId, ProvisionView
from coliziune.tools.errors import ProvisionNotFound
from coliziune.tools.store import Store, inherited_heading
from coliziune.tools.text import trim


def get_provision(
    store: Store, provision_id: str, as_of: date | None = None, max_chars: int = DEFAULT_MAX_CHARS
) -> ProvisionView:
    """One provision as in force on `as_of` (default: today), with the ids of the units inside it.

    The text is cut to `max_chars` characters, with `truncated` set. A repealed provision has empty text.
    """
    if max_chars < 1:
        raise ValueError(f"max_chars must be at least 1, got {max_chars}")
    canonical = str(ProvisionId.parse(provision_id))
    day = as_of or date.today()

    provision = store.provision(canonical)
    if provision is None:
        raise ProvisionNotFound(f"no provision {canonical} in the corpus")
    version = store.version_at(canonical, day)
    if version is None:
        raise ProvisionNotFound(f"{canonical} was not in force on {day.isoformat()}")

    text, truncated = trim(version.text, max_chars)
    return ProvisionView(
        id=canonical,
        version=version.version_id,
        act=provision.act_id,
        heading=inherited_heading(store, provision),
        text=text,
        valid_from=version.valid_from,
        valid_to=version.valid_to,
        amended_by=version.amended_by,
        children=children_in_force(store, canonical, day),
        truncated=truncated,
    )


def children_in_force(store: Store, provision_id: str, as_of: date) -> list[str]:
    """Ids of the units inside a provision that are in force on `as_of`; repealed units are left out."""
    ids = []
    for child in store.children(provision_id):
        version = store.version_at(child.id, as_of)
        if version is not None and version.text:
            ids.append(child.id)
    return ids
