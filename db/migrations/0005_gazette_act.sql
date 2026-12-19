-- Workstream 1: laws taken out of the stored Monitorul issues (docs/data-pipeline.md, "segment"),
-- kept so that a corpus rebuild does not read the same PDFs again.
create table gazette_act (
  issue_id      int not null references gazette_issue,
  entry         int not null,              -- number of the act in the issue's contents
  act_id        text not null,             -- 'lege-2011-245'
  title         text not null,
  adopted_on    date,
  pages         int[] not null,            -- pages of the issue PDF the act was read from
  text          text not null,             -- without page furniture, hyphenated words rejoined
  extracted_at  timestamptz not null,
  primary key (issue_id, entry)
);

create index gazette_act_act_idx on gazette_act (act_id);
