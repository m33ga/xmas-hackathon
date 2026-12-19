-- Workstream 2: what the bill sync needs to decide when to fetch a bill's details again.
alter table bill
  add column list_hash  text,          -- hash of the bill's entry in the portal list
  add column checked_at timestamptz;   -- last time its details were fetched

create index bill_document_bill_idx on bill_document (bill_id);
