"""`coliziune corpus index [--changed-only]`: chunks, full-text vectors and embeddings.

See docs/data-pipeline.md, "Indexing".

One chunk per paragraph: an alineat (with its points and letters), or an article that has no alineate.
Each chunk is prefixed with its law, article and caption so it makes sense alone, for example
`Codul penal al Republicii Moldova, art. 16 alin. (2), Clasificarea infracțiunilor`. Repealed versions
(empty text) get no chunk. The full-text vector uses the `ro_unaccent` configuration over `ro_fold`.

`--changed-only` indexes the versions that have no chunk yet; otherwise every chunk is rebuilt.

Vectors are kept in `embedding_cache`, keyed by the embedding model and the exact chunk text, so text that
is indexed again (after a `corpus rebuild`, which writes every version again) is not embedded again.
"""

import hashlib
import logging
from dataclasses import asdict, dataclass, field
from typing import Any

import psycopg

from coliziune.contracts.ids import ProvisionId
from coliziune.embeddings import Embedder, as_pgvector

log = logging.getLogger(__name__)

JOB = "corpus-index"
BATCH = 64

_PARAGRAPHS = """
select v.provision_id, v.valid_from, v.text, a.title, art.heading
from provision_version v
join provision p on p.id = v.provision_id
join act a on a.id = p.act_id
join provision art on art.act_id = p.act_id and art.parent_id is null
  and (p.id = art.id or p.id like art.id || '/%%')
where v.text <> ''
  and (
    (p.parent_id is not null and p.id ~ '/alin-[^/]+$')
    or (p.parent_id is null and not exists (
      select 1 from provision c where c.parent_id = p.id and c.id ~ '/alin-[^/]+$'))
  )
  and (%(act)s::text is null or p.act_id = %(act)s)
  and (not %(changed_only)s or not exists (
    select 1 from chunk k where k.provision_id = v.provision_id and k.valid_from = v.valid_from))
order by v.provision_id, v.valid_from
"""


@dataclass
class IndexStats:
    act: str | None = None
    changed_only: bool = False
    chunks: int = 0
    embedded: int = 0  # chunks whose text went to the embedding model
    reused: int = 0  # chunks whose vector came from embedding_cache
    failed: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def chunk_label(provision_id: str, act_title: str, heading: str | None) -> str:
    """`Codul penal, art. 16 alin. (2), Clasificarea infracțiunilor`."""
    pid = ProvisionId.parse(provision_id)
    parts = []
    for unit in pid.units:
        base, _, sup = unit.value.partition("-")
        value = base + sup.translate(str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹"))
        parts.append(
            {"art": f"art. {value}", "alin": f"alin. ({value})", "pct": f"pct. {value})"}.get(
                unit.kind, f"lit. {value})"
            )
        )
    label = f"{act_title}, {' '.join(parts)}"
    return f"{label}, {heading}" if heading else label


def index_corpus(
    conn: psycopg.Connection, embedder: Embedder, *, act: str | None = None, changed_only: bool = False
) -> IndexStats:
    stats = IndexStats(act=act, changed_only=changed_only)
    with conn.transaction():
        if not changed_only:
            if act is None:
                conn.execute("delete from chunk")
            else:
                conn.execute(
                    "delete from chunk where provision_id in (select id from provision where act_id = %s)",
                    (act,),
                )
        rows = conn.execute(_PARAGRAPHS, {"act": act, "changed_only": changed_only}).fetchall()
    model = getattr(embedder, "model", "") or ""
    for start in range(0, len(rows), BATCH):
        batch = rows[start : start + BATCH]
        texts = [f"{chunk_label(pid, title, heading)}\n{text}" for pid, _, text, title, heading in batch]
        vectors = _vectors(conn, embedder, model, texts, stats)
        with conn.transaction(), conn.cursor() as cur:
            cur.executemany(
                "insert into chunk (provision_id, valid_from, text, tsv, embedding)"
                " values (%s, %s, %s, to_tsvector('ro_unaccent', ro_fold(%s)), %s::vector)"
                " on conflict (provision_id, valid_from) do update set text = excluded.text,"
                " tsv = excluded.tsv, embedding = excluded.embedding",
                [
                    (pid, valid_from, text, text, vector)
                    for (pid, valid_from, *_), text, vector in zip(batch, texts, vectors, strict=True)
                ],
            )
        stats.chunks += len(batch)
        log.info("indexed %d/%d chunks", stats.chunks, len(rows))
    return stats


def _vectors(
    conn: psycopg.Connection, embedder: Embedder, model: str, texts: list[str], stats: IndexStats
) -> list[str]:
    """pgvector literals for `texts`: from embedding_cache where known, otherwise embedded and cached."""
    shas = [hashlib.sha256(text.encode("utf-8")).hexdigest() for text in texts]
    known = dict(
        conn.execute(
            "select text_sha256, embedding::text from embedding_cache"
            " where model = %s and text_sha256 = any(%s)",
            (model, shas),
        ).fetchall()
    )
    missing = [i for i, sha in enumerate(shas) if sha not in known]
    if missing:
        fresh = [as_pgvector(v) for v in embedder.embed([texts[i] for i in missing])]
        with conn.transaction(), conn.cursor() as cur:
            cur.executemany(
                "insert into embedding_cache (model, text_sha256, embedding) values (%s, %s, %s::vector)"
                " on conflict (model, text_sha256) do nothing",
                [(model, shas[i], vector) for i, vector in zip(missing, fresh, strict=True)],
            )
        known.update({shas[i]: vector for i, vector in zip(missing, fresh, strict=True)})
    stats.embedded += len(missing)
    stats.reused += len(texts) - len(missing)
    return [known[sha] for sha in shas]
