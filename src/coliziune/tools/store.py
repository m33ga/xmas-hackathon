"""Access to the corpus tables (contract 2) for the tools, and an in-memory copy of them.

The tools read the corpus only through `Store`. `MemoryStore` serves the fake tool server and the tests;
a Postgres store will serve the real one. `load_sql_fixture` reads a SQL fixture such as
`tests/fixtures/corpus/cp-sample.sql` without Postgres: its inserts run in an in-memory SQLite database,
and the rows are copied into Python objects.
"""

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Protocol

from coliziune.contracts import ActSummary, ChangeSet, ProvisionId, ProvisionVersion
from coliziune.tools import fulltext, similarity

FIXTURE_CORPUS = Path("tests/fixtures/corpus/cp-sample.sql")
"""The WS1 corpus fixture, relative to the repository root."""
FIXTURE_CORPUS_PATH = Path(__file__).resolve().parents[3] / FIXTURE_CORPUS
"""The corpus fixture in this checkout, wherever the command runs from."""
FIXTURE_CHANGE_SETS_PATH = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "changesets"
"""The WS2 change set fixtures (contract 4), one JSON file each."""

_TABLES = """
create table source_document (sha256 primary key, source, url, retrieved_at, media_type, path);
create table act (
  id primary key, kind, number, adopted_on, published_on, in_force_on, gazette_ref, title, source_sha256
);
create table provision (id primary key, act_id, parent_id, ordinal, heading);
create table provision_version (
  provision_id, valid_from, valid_to, text, amended_by, content_hash, primary key (provision_id, valid_from)
);
create table reference (from_provision, from_valid_from, to_provision, citation);
"""
"""The corpus tables of contract 2 with their primary keys but without types: SQLite only has to hold the
fixture rows, and the keys let a fixture use `on conflict (...) do nothing` as it would in Postgres."""


@dataclass(frozen=True, slots=True)
class Act:
    """One row of `act`, the columns the tools need."""

    id: str
    kind: str
    title: str
    in_force_on: date | None = None


@dataclass(frozen=True, slots=True)
class Provision:
    """One row of `provision`: a place in a law, without its text."""

    id: str
    act_id: str
    parent_id: str | None
    ordinal: int
    heading: str | None = None


@dataclass(frozen=True, slots=True)
class Reference:
    """One row of `reference`: a provision version that cites another provision."""

    from_provision: str
    from_valid_from: date
    to_provision: str
    citation: str


@dataclass(frozen=True, slots=True)
class TextMatch:
    """One full-text search result: a provision version and how well it matches."""

    version: ProvisionVersion
    score: float
    start: int
    """Where the first matched word starts in the text; -1 when only the heading matched."""
    end: int


class Store(Protocol):
    """What the tools read from the corpus."""

    def provision(self, provision_id: str) -> Provision | None:
        """The provision row, or None when the corpus does not have it."""
        ...

    def version_at(self, provision_id: str, as_of: date) -> ProvisionVersion | None:
        """The version in force on `as_of`, or None when the provision did not exist then."""
        ...

    def children(self, provision_id: str) -> list[Provision]:
        """The units directly inside a provision, in the order of the law."""
        ...

    def references_around(self, provision_id: str) -> list[Reference]:
        """References whose target is the provision, a unit around it or a unit inside it.

        For `md/cp/art-60/alin-1` that is a citation of art. 60 alin. (1), of art. 60 as a whole, and of
        art. 60 alin. (1) lit. c): a change to alin. (1) may affect each of them.
        """
        ...

    def list_acts(self, kind: str | None) -> list[ActSummary]:
        """The acts in the corpus, of one kind or all, with their number of provisions, by id."""
        ...

    def history(self, provision_id: str) -> list[ProvisionVersion]:
        """Every version of a provision, oldest first; empty when the corpus does not have it."""
        ...

    def definition_candidates(self, as_of: date, act: str | None) -> list[ProvisionVersion]:
        """Versions in force that may define a term ("Prin ... se înțelege", "... se consideră ...").
        `get_definitions` decides which ones define the term asked."""
        ...

    def versions_mentioning(self, stems: list[str], as_of: date, act: str | None) -> list[ProvisionVersion]:
        """Versions in force whose folded text contains every one of these word stems (a quick filter:
        callers check that the words form the phrase they look for)."""
        ...

    def search_text(self, query: str, as_of: date, act: str | None, limit: int) -> list[TextMatch]:
        """Full-text search over the versions in force on `as_of`, best first, at most `limit`.

        The heading of a provision (or of its article) counts as part of its text. Ignores diacritics and
        the old spelling: "pînă" and "până" match.
        """
        ...

    def search_semantic(self, query: str, as_of: date, act: str | None, limit: int) -> list[TextMatch]:
        """Search by meaning over the versions in force on `as_of`, most similar first, at most `limit`.

        Matches have no position in the text (`start` is -1): the whole provision is similar.
        """
        ...

    def change_set(self, change_set_id: str, revision: int | None = None) -> ChangeSet | None:
        """A stored change set: the given revision, or the latest one. None when there is none."""
        ...


@dataclass
class MemoryStore:
    """The corpus held in memory. Versions of each provision are kept oldest first."""

    acts: dict[str, Act]
    provisions: dict[str, Provision]
    versions: dict[str, list[ProvisionVersion]]
    references: list[Reference]
    change_sets: dict[str, list[ChangeSet]] = field(default_factory=dict)
    """Revisions of each change set, oldest first."""

    def provision(self, provision_id: str) -> Provision | None:
        """The provision row, or None when the corpus does not have it."""
        return self.provisions.get(provision_id)

    def version_at(self, provision_id: str, as_of: date) -> ProvisionVersion | None:
        """The version in force on `as_of`, or None when the provision did not exist then.

        A version is in force from `valid_from` up to the day before `valid_to`; `valid_to` is the day
        the next version starts, and None while the version is in force.
        """
        for version in reversed(self.versions.get(provision_id, [])):
            if version.valid_from > as_of:
                continue
            if version.valid_to is None or as_of < version.valid_to:
                return version
            return None
        return None

    def children(self, provision_id: str) -> list[Provision]:
        """The units directly inside a provision, in the order of the law."""
        inside = [p for p in self.provisions.values() if p.parent_id == provision_id]
        return sorted(inside, key=lambda p: p.ordinal)

    def references_around(self, provision_id: str) -> list[Reference]:
        """References whose target is the provision, a unit around it or a unit inside it."""
        around = set(enclosing_ids(provision_id))
        prefix = provision_id + "/"
        return [r for r in self.references if r.to_provision in around or r.to_provision.startswith(prefix)]

    def list_acts(self, kind: str | None) -> list[ActSummary]:
        """The acts in the corpus, of one kind or all, with their number of provisions, by id."""
        return [
            ActSummary(
                id=act.id,
                kind=act.kind,
                title=act.title,
                in_force_on=act.in_force_on,
                provisions=sum(1 for p in self.provisions.values() if p.act_id == act.id),
            )
            for act in sorted(self.acts.values(), key=lambda a: a.id)
            if kind is None or act.kind == kind
        ]

    def history(self, provision_id: str) -> list[ProvisionVersion]:
        """Every version of a provision, oldest first; empty when the corpus does not have it."""
        return list(self.versions.get(provision_id, []))

    def definition_candidates(self, as_of: date, act: str | None) -> list[ProvisionVersion]:
        """Versions in force that may define a term, in the order of the law."""
        found = [
            version
            for _, version, _ in self._in_force(as_of, act)
            if fulltext.DEFINITION_HINT_RE.search(fulltext.fold(version.text))
        ]
        return sorted(found, key=lambda version: document_order(self, version.provision_id))

    def versions_mentioning(self, stems: list[str], as_of: date, act: str | None) -> list[ProvisionVersion]:
        """Versions in force whose folded text contains every stem, in the order of the law."""
        found = [
            version
            for _, version, _ in self._in_force(as_of, act)
            if all(stem in fulltext.fold(version.text) for stem in stems)
        ]
        return sorted(found, key=lambda version: document_order(self, version.provision_id))

    def search_text(self, query: str, as_of: date, act: str | None, limit: int) -> list[TextMatch]:
        """Full-text search with the approximate matching of `fulltext`, best first, then in law order."""
        stems = fulltext.query_stems(query)
        if not stems:
            return []
        found = []
        for _, version, heading in self._in_force(as_of, act):
            match = fulltext.find(stems, heading, version.text)
            if match is not None:
                found.append(TextMatch(version=version, score=match.score, start=match.start, end=match.end))
        return self._best(found, limit)

    def search_semantic(self, query: str, as_of: date, act: str | None, limit: int) -> list[TextMatch]:
        """Search by letter-trigram similarity (`similarity`), a stand-in for embeddings."""
        if not query.strip():
            return []
        found = []
        for _, version, heading in self._in_force(as_of, act):
            score = similarity.similarity(query, f"{heading or ''} {version.text}")
            if score > 0:
                found.append(TextMatch(version=version, score=score, start=-1, end=-1))
        return self._best(found, limit)

    def change_set(self, change_set_id: str, revision: int | None = None) -> ChangeSet | None:
        """A stored change set: the given revision, or the latest one. None when there is none."""
        revisions = self.change_sets.get(change_set_id, [])
        if revision is None:
            return revisions[-1] if revisions else None
        return next((c for c in revisions if c.revision == revision), None)

    def _in_force(
        self, as_of: date, act: str | None
    ) -> Iterator[tuple[Provision, ProvisionVersion, str | None]]:
        """Each provision of `act` (or of every act) with text in force on `as_of`, and its heading."""
        for provision in self.provisions.values():
            if act is not None and provision.act_id != act:
                continue
            version = self.version_at(provision.id, as_of)
            if version is not None and version.text:
                yield provision, version, inherited_heading(self, provision)

    def _best(self, found: list[TextMatch], limit: int) -> list[TextMatch]:
        """The `limit` best matches: highest score first, then in the order of the law."""
        ranked = sorted(found, key=lambda m: (-m.score, document_order(self, m.version.provision_id)))
        return ranked[:limit]


def inherited_heading(store: Store, provision: Provision) -> str | None:
    """The provision's heading, or the heading of the nearest unit around it: an alineat gets the
    caption of its article, so a reader always sees what the article is about."""
    current: Provision | None = provision
    while current is not None:
        if current.heading:
            return current.heading
        current = store.provision(current.parent_id) if current.parent_id else None
    return None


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


def enclosing_ids(provision_id: str) -> list[str]:
    """The provision and every unit around it, innermost first: `md/cp/art-60/alin-1`, `md/cp/art-60`."""
    ids = []
    current: ProvisionId | None = ProvisionId.parse(provision_id)
    while current is not None:
        ids.append(str(current))
        current = current.parent
    return ids


def load_sql_fixture(path: Path = FIXTURE_CORPUS_PATH) -> MemoryStore:
    """Load a corpus SQL fixture (inserts into the contract 2 tables) into a `MemoryStore`."""
    db = sqlite3.connect(":memory:")
    try:
        db.executescript(_TABLES)
        db.executescript(path.read_text(encoding="utf-8"))
        return _store_from(db)
    finally:
        db.close()


def _store_from(db: sqlite3.Connection) -> MemoryStore:
    acts = {
        row[0]: Act(id=row[0], kind=row[1], title=row[2], in_force_on=_date(row[3]))
        for row in db.execute("select id, kind, title, in_force_on from act")
    }
    provisions = {
        row[0]: Provision(id=row[0], act_id=row[1], parent_id=row[2], ordinal=row[3], heading=row[4])
        for row in db.execute("select id, act_id, parent_id, ordinal, heading from provision")
    }
    versions: dict[str, list[ProvisionVersion]] = {}
    rows = db.execute(
        "select provision_id, valid_from, valid_to, text, amended_by, content_hash "
        "from provision_version order by provision_id, valid_from"
    )
    for provision_id, valid_from, valid_to, text, amended_by, content_hash in rows:
        version = ProvisionVersion(
            provision_id=provision_id,
            valid_from=valid_from,
            valid_to=valid_to,
            text=text,
            amended_by=amended_by,
            content_hash=content_hash,
        )
        versions.setdefault(provision_id, []).append(version)
    references = [
        Reference(
            from_provision=row[0],
            from_valid_from=date.fromisoformat(row[1]),
            to_provision=row[2],
            citation=row[3],
        )
        for row in db.execute("select from_provision, from_valid_from, to_provision, citation from reference")
    ]
    return MemoryStore(acts=acts, provisions=provisions, versions=versions, references=references)


def _date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value is not None else None


def load_change_sets(folder: Path = FIXTURE_CHANGE_SETS_PATH) -> dict[str, list[ChangeSet]]:
    """Every change set JSON file in `folder`, grouped by id, revisions oldest first."""
    found: dict[str, list[ChangeSet]] = {}
    for path in sorted(folder.glob("*.json")):
        change_set = ChangeSet.model_validate_json(path.read_text(encoding="utf-8"))
        found.setdefault(change_set.id, []).append(change_set)
    for revisions in found.values():
        revisions.sort(key=lambda c: c.revision)
    return found


def load_benchmark_change_sets(path: Path) -> dict[str, list[ChangeSet]]:
    """Load only amendment inputs; expected answers never enter the tool store."""
    from coliziune.contracts import GoldenCase

    found: dict[str, list[ChangeSet]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        case = GoldenCase.model_validate_json(line)
        change_set = case.change_set
        revisions = found.setdefault(change_set.id, [])
        if revisions and revisions[0] != change_set:
            raise ValueError(f"benchmark must use a single revision per change set id: {change_set.id}")
        if not revisions:
            revisions.append(change_set)
    return found
