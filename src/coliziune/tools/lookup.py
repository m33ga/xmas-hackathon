"""Lookup tools of contract 5: `get_provision`, `get_article`, `get_history` and `list_acts`."""

from datetime import date

from coliziune.contracts import (
    DEFAULT_MAX_CHARS,
    ActSummary,
    ArticleView,
    HistoryEntry,
    ProvisionId,
    ProvisionView,
    validate_act_id,
)
from coliziune.contracts import provision_id as build_id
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


def get_article(
    store: Store, act: str, article: str, as_of: date | None = None, max_chars: int = DEFAULT_MAX_CHARS
) -> ArticleView:
    """A whole article as in force on `as_of`, with every unit inside it expanded, in the order of the law.

    `article` is written as in the law or as in an id: "326", "106¹", "106^1" and "106-1" are the same.
    Each unit's text is cut to `max_chars` on its own.
    """
    validate_act_id(act)
    pid = str(build_id(act, art=article))
    day = as_of or date.today()
    return _article_view(store, get_provision(store, pid, day, max_chars), day, max_chars)


def _article_view(store: Store, view: ProvisionView, day: date, max_chars: int) -> ArticleView:
    children = [
        _article_view(store, get_provision(store, child, day, max_chars), day, max_chars)
        for child in view.children
    ]
    return ArticleView(**view.model_dump(exclude={"children"}), children=children)


def get_history(store: Store, provision_id: str, max_chars: int = DEFAULT_MAX_CHARS) -> list[HistoryEntry]:
    """Every version of a provision, oldest first, each with the act that amended it."""
    if max_chars < 1:
        raise ValueError(f"max_chars must be at least 1, got {max_chars}")
    canonical = str(ProvisionId.parse(provision_id))
    versions = store.history(canonical)
    if not versions:
        raise ProvisionNotFound(f"no provision {canonical} in the corpus")
    entries = []
    for version in versions:
        text, truncated = trim(version.text, max_chars)
        entries.append(
            HistoryEntry(
                version=version.version_id,
                valid_from=version.valid_from,
                valid_to=version.valid_to,
                amended_by=version.amended_by,
                text=text,
                truncated=truncated,
            )
        )
    return entries


def list_acts(store: Store, kind: str | None = None) -> list[ActSummary]:
    """The corpus map: every act, or every act of one kind ("code", "law", ...), with its provisions."""
    return store.list_acts(kind)
