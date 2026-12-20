-- Workstream 1: embeddings already computed, keyed by the embedding model and the exact chunk text.
-- `corpus rebuild` writes every provision version again, which drops their chunks; with this cache
-- `corpus index` then reuses the vectors of unchanged text instead of embedding the whole code again.
create table embedding_cache (
  model        text not null,
  text_sha256  text not null,
  embedding    vector(1024) not null,
  created_at   timestamptz not null default now(),
  primary key (model, text_sha256)
);
