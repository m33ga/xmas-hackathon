-- Workstream 1: Monitorul Oficial issues as the search lists them, and the PDF stored for each.
create table gazette_issue (
  id             int primary key,          -- issue id on monitorul.gov.md (not chronological)
  number         text not null,            -- '72-74'
  published_on   date not null,
  access         text,                     -- access label shown by the search, e.g. 'Acces limitat'
  parts          int[] not null,           -- parts with their own PDF; empty for single-file issues
  contents       jsonb not null,           -- acts as listed: part, issuer, number, title, act number and date
  list_hash      text not null,            -- hash of the listing entry, to notice when it changes
  document       text,                     -- which PDF was stored: 'part-1' or 'issue'
  source_sha256  text references source_document,
  checked_at     timestamptz not null      -- last time the listing entry was read
);

create index gazette_issue_published_idx on gazette_issue (published_on);
