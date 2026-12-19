-- Workstream 1: an adopted bill linked to the law it became, once the law is in the stored Monitorul
-- (docs/architecture.md, review flows, step 8). The link comes from the Parliament portal's
-- `OfficialGazetteNumber` and `AdoptionNumber` and the issue's contents.
create table bill_act (
  bill_id     uuid primary key references bill,
  act_id      text not null,               -- 'lege-2026-287'
  issue_id    int not null references gazette_issue,
  entry       int not null,                -- number of the law in the issue's contents
  gazette_ref text not null,               -- 'MO645-648/15.12.2026 art.1041'
  linked_at   timestamptz not null
);

create index bill_act_act_idx on bill_act (act_id);
