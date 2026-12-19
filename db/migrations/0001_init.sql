-- Initial schema, from docs/contracts.md section 2.
create extension if not exists vector;
create extension if not exists unaccent;

create table source_document (
  sha256        text primary key,
  source        text not null,            -- 'monitorul' | 'parlament'
  url           text not null,
  retrieved_at  timestamptz not null,
  media_type    text not null,
  path          text not null             -- file under data/raw/
);

create table act (
  id               text primary key,      -- 'cp', 'lege-2024-1'
  kind             text not null,         -- 'code' | 'law' | 'decision' | 'constitution' | ...
  number           text,
  adopted_on       date,
  published_on     date,
  in_force_on      date,
  gazette_ref      text,                  -- 'MO72-74/14.04.2009 art.195'
  title            text not null,
  source_sha256    text references source_document
);

create table provision (
  id          text primary key,           -- contract 1
  act_id      text not null references act,
  parent_id   text references provision,
  ordinal     int not null,               -- order among siblings
  heading     text                        -- article caption, when any
);

create table provision_version (
  provision_id   text not null references provision,
  valid_from     date not null,
  valid_to       date,                    -- null while in force
  text           text not null,           -- empty when repealed
  amended_by     text references act,     -- null for the base text
  content_hash   text not null,
  primary key (provision_id, valid_from)
);

create table reference (
  from_provision  text not null,
  from_valid_from date not null,
  to_provision    text not null references provision,
  citation        text not null,          -- the text as written, e.g. 'art.16 alin.(2)'
  foreign key (from_provision, from_valid_from) references provision_version
);

create table amendment (
  id             bigserial primary key,
  amending_act   text not null references act,
  op             jsonb not null,          -- contract 3
  applied        boolean not null default false,
  problem        text                     -- why it could not be applied
);

create table chunk (
  provision_id   text not null,
  valid_from     date not null,
  text           text not null,           -- with law, article and heading prefix
  tsv            tsvector not null,
  embedding      vector(1024) not null,
  primary key (provision_id, valid_from),
  foreign key (provision_id, valid_from) references provision_version
);

-- Workstream 2
create table bill (
  id                  uuid primary key,   -- Parliament portal id
  registration_number int,
  registered_on       date,
  title               text not null,
  kind                text,               -- 'Proiect de lege organică' ...
  status              text,
  responsible_committee text,
  authors             jsonb not null,
  details             jsonb not null,     -- raw GetMaterialDetails response
  content_hash        text not null,
  updated_at          timestamptz not null
);

create table bill_document (
  id            uuid primary key,         -- Parliament document id
  bill_id       uuid not null references bill,
  title         text not null,
  kind          text not null,            -- 'integral' | 'editable' | 'opinion' | 'report' | 'other'
  source_sha256 text references source_document,
  text          text
);

create table change_set (
  id            text not null,            -- contract 4
  revision      int not null,
  bill_id       uuid references bill,     -- null for manual proposals
  body          jsonb not null,           -- contract 4
  created_at    timestamptz not null,
  primary key (id, revision)
);

-- Workstream 4
create table member (
  id          uuid primary key,
  name        text not null,
  role        text not null,              -- 'member' | 'admin'
  token_hash  text not null,
  active      boolean not null default true,
  created_at  timestamptz not null
);

create table review (
  id             uuid primary key,
  change_set_id  text not null,
  revision       int not null,
  model          text not null,
  mode           text not null,           -- 'bare' | 'rag' | 'harness'
  priority       int not null,            -- 0 manual (first), 10 bills (overnight)
  status         text not null,           -- 'queued' | 'running' | 'done' | 'failed'
  result         jsonb,                   -- contract 7
  created_at     timestamptz not null,
  finished_at    timestamptz,
  foreign key (change_set_id, revision) references change_set
);

create table pipeline_run (
  id          bigserial primary key,
  job         text not null,              -- 'sync-gazette' | 'sync-bills' | 'review-queue'
  started_at  timestamptz not null,
  finished_at timestamptz,
  stats       jsonb,
  error       text
);

-- Romanian full-text search that ignores diacritics ("pînă" and "până" match).
create text search configuration ro_unaccent (copy = romanian);
alter text search configuration ro_unaccent
  alter mapping for hword, hword_part, word with unaccent, romanian_stem;

create index provision_act_idx on provision (act_id);
create index provision_parent_idx on provision (parent_id);
create index provision_version_in_force_idx on provision_version (provision_id) where valid_to is null;
create index reference_to_idx on reference (to_provision);
create index reference_from_idx on reference (from_provision, from_valid_from);
create index chunk_tsv_idx on chunk using gin (tsv);
create index chunk_embedding_idx on chunk using hnsw (embedding vector_cosine_ops);
create index bill_registered_idx on bill (registered_on);
create index review_queue_idx on review (status, priority, created_at);

-- Old and new spelling write the same sound as î and â ("pînă", "până"). Unaccent alone maps them to
-- different letters, so fold â to î first. Use ro_fold on both indexed text and queries.
create function ro_fold(t text) returns text
  language sql immutable parallel safe
  return translate(t, 'âÂ', 'îÎ');
