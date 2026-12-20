# Contracts

The interfaces between workstreams. Everything here is shared: a change goes through a pull request reviewed by the owner of every workstream that produces or consumes it. Python types for these formats live in `src/coliziune/contracts/` as Pydantic models, and that package is the single source of truth once it exists.

| Contract | Producer | Consumers |
|---|---|---|
| 1. Provision ids | Workstream 1 | All |
| 2. Database schema | Workstream 1 (bills tables: Workstream 2, reviews tables: Workstream 4) | All |
| 3. Amendment operation | Workstream 2 | Workstreams 1, 3, 4 |
| 4. Change set | Workstream 2 | Workstreams 3, 4, 5 |
| 4a. Proposal edits | UI | Workstreams 2, 4 |
| 5. MCP tools | Workstream 3 | Workstreams 4, 5 |
| 6. Check finding | Workstream 3 | Workstream 4 |
| 7. Review request and result | Workstream 4 | Workstream 5, UI |
| 8. Model registry | Workstream 4 | Workstream 5 |
| 9. HTTP API | Workstream 4 | UI, Workstream 5 |
| 10. Golden set and run results | Workstream 5 | Workstream 4 |
| 11. Command line | Each owner | Workstream 4 (scheduler) |

Conventions for every format:

- JSON uses `snake_case` keys.
- Dates are ISO `YYYY-MM-DD`; timestamps are ISO 8601 with time zone.
- Text is UTF-8, normalised as in [data-pipeline.md](data-pipeline.md): ș and ț with comma below.
- A format that changes incompatibly gets a new `schema_version`.

## 1. Provision ids

```
md/{act}/{unit}[/{unit}...]
```

| Part | Form | Examples |
|---|---|---|
| `act` | Short code for codes and the Constitution, otherwise `{type}-{year}-{number}` | `cp` (Criminal Code), `cpp`, `cc` (Contravention Code), `cf` (Fiscal Code), `const`, `lege-2024-1`, `hp-2023-48` |
| `unit` | `art-{n}`, `alin-{n}`, `lit-{x}`, `pct-{n}` | `art-326`, `alin-1`, `lit-b`, `pct-3` |
| Superscripts | `-{n}` after the number | art. 106¹ is `art-106-1`; alin. (1¹) is `alin-1-1` |

Examples: `md/cp/art-326/alin-1`, `md/cp/art-106-1/alin-2`, `md/cf/art-102/alin-10/lit-e`.

Rules:

- An id names a place in a law, not a text. It never changes; each text change creates a new version.
- A version is addressed as `{provision_id}@{valid_from}`, for example `md/cp/art-326/alin-1@2024-01-25`.
- The act codes table lives in `src/coliziune/contracts/acts.py`. New codes are added there.

## 2. Database schema

Postgres 16 with extensions `vector` and `unaccent`. Migrations live in `db/migrations/` and are the source of truth; this is the agreed starting point.

```sql
create table source_document (
  sha256        text primary key,
  source        text not null,            -- 'monitorul' | 'parlament' | 'registru' (State Register snapshot)
  url           text not null,
  retrieved_at  timestamptz not null,
  media_type    text not null,
  path          text not null             -- file under data/raw/
);

create table act (
  id               text primary key,      -- 'cp', 'lege-2024-1'
  kind             text not null,         -- 'code' | 'law' | 'decision' | 'constitution' | 'snapshot' | ...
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
  amended_by     text references act,     -- null for the base text; a `snapshot` act (`registru-2019-985`) for the backup corpus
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

-- Workstream 1: Monitorul Oficial issues as listed, and the PDF stored for each (0004)
create table gazette_issue (
  id             int primary key,          -- issue id on monitorul.gov.md (not chronological)
  number         text not null,            -- '72-74'
  published_on   date not null,
  access         text,                     -- access label shown by the search
  parts          int[] not null,           -- parts with their own PDF; empty for single-file issues
  contents       jsonb not null,           -- [{part, issuer, number, title, act_number, act_date}]
  list_hash      text not null,            -- hash of the listing entry
  document       text,                     -- 'part-1' | 'issue': which PDF was stored
  source_sha256  text references source_document,
  checked_at     timestamptz not null
);

-- Workstream 1: an adopted bill linked to the law it became, filled by `gazette sync` (0006)
create table bill_act (
  bill_id     uuid primary key references bill,
  act_id      text not null,               -- 'lege-2026-287'
  issue_id    int not null references gazette_issue,
  entry       int not null,                -- number of the law in the issue's contents
  gazette_ref text not null,               -- 'MO645-648/15.12.2026 art.669'
  linked_at   timestamptz not null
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
  updated_at          timestamptz not null,
  list_hash           text,               -- hash of the bill's entry in the portal list (0002)
  checked_at          timestamptz         -- last time its details were fetched (0002)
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
  job         text not null,              -- 'sync-gazette' | 'sync-bills' | 'review-queue' | 'corpus-rebuild'
  started_at  timestamptz not null,
  finished_at timestamptz,
  stats       jsonb,
  error       text
);
```

## 3. Amendment operation

One instruction from an amending law or a bill, parsed. Produced by the amendment parser (`coliziune.amendments.parse(text, context) -> ParseResult`).

```json
{
  "schema_version": 1,
  "target": "md/cp/art-326/alin-1",
  "op": "replace",
  "text": "(1) Pretinderea, acceptarea sau primirea ...",
  "position": null,
  "find": null,
  "source": {
    "act": "lege-2024-1",
    "unit": "art. I pct. 5",
    "quote": "La articolul 326, alineatul (1) va avea următorul cuprins: ..."
  },
  "confidence": "rule"
}
```

| Field | Values |
|---|---|
| `op` | `replace` (whole unit), `insert` (new unit), `repeal`, `substitute` (words inside a unit), `delete_words`, `append_words` |
| `target` | For `insert`, the id the new unit will have |
| `position` | For `insert`: `{"after": "<id>"}` or `{"before": "<id>"}` |
| `find` | For `substitute` and `delete_words`: the words to find; `text` holds the replacement |
| `confidence` | `rule` (matched a known formula), `model` (resolved with model help, needs review), `unparsed` |
| `source` | Where the instruction came from. `null` for operations built from manual edits (contract 4a) |

`ParseResult` is `{"ops": [...], "unparsed": [{"quote": "...", "reason": "..."}]}`. Nothing is guessed: an instruction the parser cannot read goes to `unparsed`.

## 4. Change set

What a review runs on: the operations of one bill or one manual proposal against a fixed base date. See the review flows in [architecture.md](architecture.md#review-flows).

```json
{
  "schema_version": 1,
  "id": "bill-484-2026",
  "revision": 1,
  "status": "reviewable",
  "title": "Proiectul de lege pentru modificarea articolului 102 din Codul fiscal",
  "origin": {"kind": "bill", "bill_id": "13273374-7799-4689-8965-4279d9dedb68"},
  "base_date": "2026-12-18",
  "purpose": "Text from the bill's explanatory note, when available",
  "ops": [ "... amendment operations (contract 3) ..." ],
  "unparsed": [ "... as in contract 3 ..." ]
}
```

| Field | Values |
|---|---|
| `id` | `bill-{registration number}-{year}` for bills, `manual-{uuid}` for manual proposals. Stays the same across revisions |
| `revision` | 1, 2, ... A new revision is created when a bill's text or a proposal's edits change. Reviews name the revision they ran on |
| `status` | `reviewable`, or `not_reviewable` when no operation could be built (for example, the bill amends a law we have not consolidated) |
| `origin` | `{"kind": "bill", "bill_id": ...}` or `{"kind": "manual", "author": <member id>, "from_bill": null}`; `from_bill` is set when the proposal started from a bill |
| `base_date` | The date of the provision versions the ops apply to |

## 4a. Proposal edits

What the UI sends for a manual proposal. The server turns it into a change set with `coliziune.amendments.from_edits(draft, PostgresText(conn))` (workstream 2): `edit` becomes `replace`, `insert` becomes `insert`, `repeal` becomes `repeal`, all with `confidence: "rule"`. Problems raise `EditsRejected` (or `StaleEdits`), listing every rejected edit at once.

```json
{
  "title": "Pedeapsă mai mică pentru corupere pasivă",
  "purpose": "optional",
  "base_date": "2026-12-19",
  "from_bill": null,
  "edits": [
    {"action": "edit", "target": "md/cp/art-326/alin-1", "text": "(1) Pretinderea, acceptarea sau primirea ..."},
    {"action": "insert", "target": "md/cp/art-326/alin-1-1", "position": {"after": "md/cp/art-326/alin-1"}, "text": "(1¹) ..."},
    {"action": "repeal", "target": "md/cp/art-326/alin-3"}
  ]
}
```

An edit whose target has a newer version than `base_date` is rejected with the current text. The inverse, `coliziune.amendments.render(change_set)`, writes the operations as amendment wording in the official form; `parse(render(x))` must return the operations of `x`.

## 5. MCP tools

Served by `coliziune.tools` over MCP (stdio for local clients, streamable HTTP for the harness). Every tool takes an optional `as_of` date (default: today) and returns JSON. Long texts are trimmed to `max_chars` (default 2000) with `"truncated": true`.

| Tool | Input | Output |
|---|---|---|
| `list_acts` | `kind?` | `[{id, kind, title, in_force_on, provisions}]`: the corpus map |
| `get_provision` | `id, as_of?` | `{id, version, act, heading, text, valid_from, valid_to, amended_by, children: [id]}` |
| `get_article` | `act, article, as_of?` | The article with all its units, same shape as `get_provision` with `children` expanded |
| `who_cites` | `id, as_of?, limit?` | `[{from_id, version, citation, snippet}]` |
| `search_text` | `query, act?, as_of?, limit?` | `[{id, version, heading, snippet, score}]` using full-text search |
| `search_semantic` | `query, act?, as_of?, limit?` | Same shape, using embeddings |
| `get_definitions` | `term, act?` | `[{id, version, snippet}]` from definition provisions |
| `get_history` | `id` | `[{version, valid_from, valid_to, amended_by, text}]` |
| `get_change_set` | `id, revision?` | Contract 4 |
| `apply_change_set` | `id, provision_id` | `{before, after}` text of one target after applying the ops |
| `run_checks` | `change_set_id` | `[finding]` (contract 6) |

Every result carries `version` ids (`{provision_id}@{valid_from}`). The harness records them for the grounding guard.

**How the harness connects.** Over streamable HTTP at `TOOLS_URL` (default `http://127.0.0.1:8765/mcp`). A list result may be returned bare or wrapped as `{"result": [...]}`. `rag` mode needs `search_text` and `search_semantic`. `harness` mode needs `get_provision`, `who_cites` and `run_checks`, and offers the model `get_article`, `get_definitions`, `get_history` and the two searches when the server has them. The harness pins `as_of` itself, so the model never sets it. `tests/harness/sample_tools.py` is a working reference over six real provisions (`uv run python tests/harness/sample_tools.py --http 8765`). Tool names, argument names and output fields must match this table.

## 6. Check finding

Produced by deterministic checks and by the model; the same shape for both.

```json
{
  "kind": "category_change",
  "severity": "high",
  "title": "Offence moves to a less serious category",
  "explanation": "The maximum penalty falls from 7 to 5 years, so under art. 16 the offence becomes 'mai puțin gravă' ...",
  "target": "md/cp/art-326/alin-1",
  "citations": ["md/cp/art-16/alin-3@2009-04-14", "md/cp/art-60/alin-1@2009-04-14"],
  "source": "check"
}
```

| Field | Values |
|---|---|
| `kind` | `broken_reference`, `category_change`, `limitation_change`, `removed_safeguard`, `undefined_term`, `affected_provision`, `conflict`, `other` |
| `severity` | `high`, `medium`, `low` |
| `source` | `check` (rule-based) or `model` |

## 7. Review request and result

Request:

```json
{"change_set_id": "bill-484-2026", "revision": 1, "model": "qwen3-8b-q4", "mode": "harness", "tool_budget": 8}
```

`revision` defaults to the latest.

Result:

```json
{
  "schema_version": 1,
  "review_id": "0b6f...",
  "change_set_id": "bill-484-2026",
  "revision": 1,
  "model": "qwen3-8b-q4",
  "mode": "harness",
  "findings": [ "... contract 6 ..." ],
  "affected": ["md/cf/art-101/alin-1", "md/cf/art-102/alin-14"],
  "risk_score": 60,
  "grounding": {"retrieved": 37, "cited": 9, "rejected": 1, "dropped": 0},
  "usage": {"tokens_in": 18450, "tokens_out": 1210, "tool_calls": 11, "seconds": 74.2},
  "hardware": "see model registry",
  "finished_at": "2026-12-20T10:15:00+02:00"
}
```

`affected` lists provision ids the review considers affected, used for recall and precision. `risk_score` (0 to 99) is derived from the findings and recomputed whenever a result is loaded. Findings with the same `kind` and `target` count once, at their highest severity. Each counted finding adds its weight (high 0.5, medium 0.2, low 0.07, halved when it cites nothing) to the risk that is left: `round(100 · (1 - ∏(1 - w)))`, capped at 99. One high finding scores 50, two 75, three 88; a review with no findings scores 0. The UI shows 50 and above as high risk, 20 to 49 as medium.

## 8. Model registry

`config/models.yaml`, read by the harness (which builds a Pydantic AI model from each entry) and the benchmark runner.

```yaml
models:
  - id: qwen3-8b-q4                 # our name, used everywhere
    endpoint: http://localhost:1234/v1
    model: qwen/qwen3-8b            # name the server expects
    tool_calling: native            # native (OpenAI tools) | structured (prompted JSON actions)
    context: 32768
    temperature: 0.1
    timeout: 3600                   # optional: seconds to wait for one answer (default 600); more on a machine without a GPU
    notes: Q4_K_M, LM Studio
default: qwen3-8b-q4                # optional: the model for reviews that name none; the first if unset
hardware: "fill in: CPU, GPU, VRAM, RAM"
```

The entries above are examples. The model list is chosen by the benchmark.

## 9. HTTP API

FastAPI, prefix `/api/v1`. Responses are JSON. All `GET` endpoints are public and need no login; they are rate limited per IP. Every `POST` needs a member token, `Authorization: Bearer <token>`, and returns 401 without one. See [architecture.md](architecture.md#access).

| Method and path | Returns |
|---|---|
| `GET /health` | `{status: ok\|degraded, db, model_endpoint}` (the default model's endpoint) |
| `GET /bills?status&page` | Bills with their latest review summary |
| `GET /bills/{id}` | Bill details, documents, change set |
| `GET /change-sets/{id}?revision` | Contract 4, latest revision by default |
| `GET /change-sets/{id}/render?revision` | The revision as amendment wording in the official form: `{id, revision, text}` |
| `GET /change-sets/{id}/reviews` | Every review of the change set, newest revision first: `[{review_id, revision, superseded, model, mode, status, risk_score}]`; `superseded` is true when a newer revision exists |
| `POST /proposals?model&mode` | Member only. Create a manual proposal (contract 4a), returns `{id, revision, review_id}` and queues its review (default model, `harness`) |
| `POST /proposals/{id}/revisions?model&mode` | Member only, author of the proposal (else 403). Submit new edits (contract 4a), returns `{id, revision, review_id}` and queues its review |
| `POST /reviews` | Member only. Queue a review (contract 7 request; `model` defaults to the registry default and `mode` to `harness`, so `{change_set_id}` is enough), returns `{review_id}` |
| `GET /reviews/{id}` | `{review_id, change_set_id, revision, superseded, model, mode, status, created_at, finished_at, error, result}`: status and, when done, the contract 7 result |
| `GET /provisions/{id}?as_of` | Same as the `get_provision` tool |
| `GET /provisions/{id}/history` | Same as the `get_history` tool |
| `GET /search?q&mode=text\|semantic&as_of` | Search hits |
| `GET /proposals?author&page` | Manual proposals with their latest revision and review |
| `GET /members/{id}` | Public profile of a member: name, role |
| `GET /runs?job&limit` | The pipeline run log, newest first: `[{id, job, started_at, finished_at, stats, error}]` |

**Public access** (`coliziune ops tunnel`): for the demo the API is reached through an ngrok tunnel, so the base URL is the tunnel URL plus `/api/v1`, e.g. `https://<name>.ngrok-free.dev/api/v1` (set `NGROK_DOMAIN` to keep it stable). Free ngrok answers browsers with an HTML warning page unless the request sends the header `ngrok-skip-browser-warning` (any value), so the UI sends it on every request; CORS allows it. Behind the tunnel, run the API with `CORS_ORIGINS` set to the Pages origin (e.g. `https://<owner>.github.io`) and `TRUST_FORWARDED=1`, so rate limits apply per real client.

Lists are paged by 50: `{page, page_size, total, items}`. Proposal edits that target text changed after their base date get 409 with the current text of each (`detail.rejections`); other impossible edits get 422. Interactive docs: `/api/v1/docs`.

**Static export** (`coliziune ops export`, nightly): the same JSON as the API, as files, for when the PC or tunnel is down. Swap the API base for the export base and add `.json`: `bills.json` and `proposals.json` (all items, `{total, items}`), `bills/{id}.json`, `change-sets/{id}.json` (latest revision), `change-sets/{id}/render.json`, `change-sets/{id}/reviews.json`, `reviews/{id}.json` (done reviews), and `index.json` with `exported_at` and counts. Every provision that an exported change set targets, or that an exported review names (finding targets, cited versions, `affected`), is exported too: `provisions/{id}.json` as `GET /provisions/{id}` answers on the export day (absent when it is not in force then, or not in the corpus, e.g. the target of an insert) and `provisions/{id}/history.json` as `GET /provisions/{id}/history`.

## 10. Golden set and run results

Golden cases: `bench/golden/*.jsonl`, one case per line.

```json
{
  "id": "cp-326-penalty-cut",
  "task": "affected_provisions",
  "change_set": { "... contract 4 ..." },
  "expected": {
    "affected": ["md/cp/art-16/alin-3", "md/cp/art-60/alin-1"],
    "findings": [{"kind": "category_change", "target": "md/cp/art-326/alin-1"}]
  },
  "derived_from": "reference graph + art. 16 rule",
  "checked_by": "name or null",
  "tags": ["penalty_category"]
}
```

`tags` says how the case was built (for example `repeal_cited`, `penalty_same_category`), for breakdowns in the report. A case with no expected findings is a clean case: any finding of a scored kind there is a false alarm. The `dev`/`test` split is not stored in the case; it is fixed by the SHA-256 of the case id (`coliziune.bench.golden.split_of`) and written next to each set as `{name}.split.tsv`.

| `task` | Scored on |
|---|---|
| `affected_provisions` | Recall and precision of `affected` |
| `broken_reference` | Finding of kind `broken_reference` on the right target |
| `category_change`, `limitation_change` | Finding kind and target |
| `question` | `expected.answer_ids`: provisions the answer must cite |

Run results: `bench/runs/{run_id}/results.jsonl`, one line per case, model, mode and repeat, next to `meta.json` (golden set and corpus hashes, the registry entries of the models, modes, split, repeats, tool budget, git commit, hardware):

```json
{
  "case_id": "...", "model": "...", "mode": "harness", "repeat": 1,
  "result": { "... contract 7, or null when the review failed ..." },
  "error": "null, or why the review failed",
  "scores": {
    "recall": 0.5, "precision": 1.0, "invalid_citations": 0,
    "true_positives": 1, "false_positives": 0, "false_negatives": 1, "false_alarm": null,
    "affected_recall": null, "affected_precision": null,
    "citations": 3, "delivered_citations": 3, "delivered_invalid": 0
  },
  "gpu": {"energy_wh": 0.71, "mean_power_w": 52.3, "peak_memory_mib": 5810, "samples": 196}
}
```

| Score | Meaning |
|---|---|
| `true_positives`, `false_positives`, `false_negatives` | Findings of the rule-labelled kinds (`broken_reference`, `category_change`, `limitation_change`, on every case whose task is one of them) and the kinds of `expected.findings`, matched on kind and target; a target matches the expected provision, a unit inside it or the unit around it |
| `recall`, `precision` | Of this case, on findings, or on provision ids for `affected_provisions` and `question`. A correct empty answer scores 1 for both, a false alarm 0 for precision; a failed review has recall 0 |
| `false_alarm` | Clean cases only: the review reported a finding of the case's kinds |
| `citations` | Citations the model wrote, before the grounding guard (`grounding.cited`) |
| `invalid_citations` | Of those: malformed, not a version in the corpus, or rejected by the guard in harness mode |
| `delivered_citations`, `delivered_invalid` | Citations in the review as delivered, and those not in the corpus |
| `affected_recall`, `affected_precision` | Against `expected.affected`, when the case lists provisions |

Each line also records `git_commit`, the code the review ran with, so a run resumed on newer code shows which reviews ran on which commit; `meta.json` records `main_commit`, the commit of main the checkout is based on.

A failed review (`result` null) is scored as a review with no findings. `gpu` is null where `nvidia-smi` is not available.

## 11. Command line

One entry point, `coliziune`, with a group per workstream. The scheduler only calls these commands.

| Command | Owner |
|---|---|
| `coliziune gazette sync [--since DATE] [--until DATE] [--limit N]` | Workstream 1 |
| `coliziune corpus rebuild --act cp` | Workstream 1 |
| `coliziune corpus index [--changed-only]` | Workstream 1 |
| `coliziune corpus import-snapshot --act cp [--file F] [--replay]` (backup corpus, never scheduled) | Workstream 1 |
| `coliziune bills sync` | Workstream 2 |
| `coliziune tools serve [--http PORT]` | Workstream 3 |
| `coliziune api serve` | Workstream 4 |
| `coliziune reviews run --change-set FILE --model M --mode harness` (one review, no database) | Workstream 4 |
| `coliziune reviews queue ID [--revision N] [--model M] [--mode harness]` | Workstream 4 |
| `coliziune reviews queue-bills` (bill revisions without a review, priority 10) | Workstream 4 |
| `coliziune reviews run-queue [--max-priority 0] [--watch SECONDS]` | Workstream 4 |
| `coliziune members add --name N --role member` (prints the token once) | Workstream 4 |
| `coliziune ops daily` / `ops schedule --at 02:00` (steps in `config/schedule.yaml`) | Workstream 4 |
| `coliziune ops export [--out data/export]`, `coliziune ops runs` | Workstream 4 |
| `coliziune ops tunnel [--port 8000] [--domain D]` (ngrok in front of the API, until Ctrl+C) | Workstream 4 |
| `coliziune ops bootstrap` (once on a fresh machine, steps in `config/bootstrap.yaml`) | Workstream 4 |
| `coliziune ops check [db] [model] [tools] [embeddings]` (exits 1 if one does not answer) | Workstream 4 |
| `coliziune ops up [--worker] [--tunnel]` (tool server, API, worker, tunnel; Ctrl+C stops all) | Workstream 4 |
| `coliziune ops seed-demo [--rotate-tokens]` (demo members and proposals, idempotent) | Workstream 4 |
| `coliziune bench run --models a,b [--modes bare,rag,harness] [--split test] [--golden FILE] [--corpus FILE] [--tools-url URL] [--run-id ID] [--repeats N]` (resumable) | Workstream 5 |
| `coliziune bench report RUN_ID... [--out docs/benchmark.md]` | Workstream 5 |
| `coliziune bench build-golden`, `coliziune bench export-corpus` | Workstream 5 |

Every command exits non-zero on failure and writes a `pipeline_run` row; the `bench` commands, run by hand and never by the scheduler, write none.
