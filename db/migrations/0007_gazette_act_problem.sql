-- Workstream 1: a law the extractor could not find in its issue is recorded with the reason, so the
-- nightly corpus rebuild does not open the same PDF again. Clear the row to have it read again
-- (after an extractor fix): delete from gazette_act where problem is not null.
alter table gazette_act add column problem text;
