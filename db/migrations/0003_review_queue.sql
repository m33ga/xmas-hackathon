-- Workstream 4: what the review queue needs beyond the 0001 `review` table.
-- The worker's lookup (status, priority, created_at) is already indexed by review_queue_idx in 0001.
alter table review
  add column tool_budget int not null default 8,   -- contract 7 request
  add column started_at  timestamptz,
  add column error       text;                     -- why a failed review failed

create index review_change_set_idx on review (change_set_id, revision);
