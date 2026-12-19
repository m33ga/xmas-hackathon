# Workstreams

Five people, five parts. Each part has one owner, a clear boundary and its own folder, so all five can work at the same time. Parts meet only through the [contracts](contracts.md).

| # | Workstream | Code | Produces | Consumes |
|---|---|---|---|---|
| 1 | Corpus: gazette ingestion and consolidation | `sources/monitorul`, `extract`, `corpus` | Acts, provisions, versions, references, chunks (contracts 1, 2) | Amendment parser (2) |
| 2 | Bills and amendment parser | `sources/parlament`, `amendments`, `bills` | Amendment operations, bills, change sets (3, 4) | Provisions (1) |
| 3 | MCP tools and checks | `tools` | MCP tools, check findings (5, 6) | Provisions (1), change sets (2) |
| 4 | Harness, API and operations | `harness`, `api`, `ops`, repo scaffold | Reviews, HTTP API, model registry, scheduler, demo setup (7, 8, 9) | Tools (3) |
| 5 | Evaluation | `bench` | Golden set, benchmark runs, report (10) | Reviews (4), corpus (1) |

## How we avoid waiting on each other

- **Contracts first.** The formats in [contracts.md](contracts.md) are agreed before code. Changes go through a pull request reviewed by every affected owner.
- **Fixtures on day one.** Each producer commits a small, hand-made sample of its output to `tests/fixtures/` before the real thing works, so consumers build against it:

| Fixture | From | Content |
|---|---|---|
| `fixtures/corpus/cp-sample.sql` | 1 | About 30 Criminal Code provisions (art. 16, 60, 326 and the articles that cite them) with references |
| `fixtures/changesets/*.json` | 2 | Three change sets: one real bill, one Criminal Code penalty change, one with a broken reference |
| `fixtures/tools/*.json` | 3 | Recorded tool responses for the change sets above |
| `fixtures/reviews/*.json` | 4 | One review result per mode for one change set |
| `bench/golden/smoke.jsonl` | 5 | Five golden cases on the fixture corpus |

- **Fakes.** Workstream 3 provides an in-memory tool server over the fixtures. Workstream 4 provides a scripted fake model. Tests use fakes; only end-to-end runs need Postgres and LM Studio.
- **One integration branch rule.** Everything merges to `main` through small pull requests; `main` always passes CI.

## 1. Corpus: gazette ingestion and consolidation

Owns everything from the Monitorul Oficial to rows in Postgres. Details: [data-pipeline.md](data-pipeline.md).

**Responsible for**
- Monitorul fetcher: issue listing, PDF download, raw store with sha256.
- Column-aware text extraction, OCR fallback.
- Segmenting issues into acts; parsing acts into provisions; normalisation.
- Reference linking ("art. 16 alin. (2)" to provision ids).
- Consolidation: replaying amending acts on the 2009 Criminal Code base text, using the parser from workstream 2.
- Verification of rebuilt texts against independent snapshots, with a reported match rate.
- Chunking, full-text vectors and embeddings (bge-m3), incremental reindex.
- Database migrations for corpus tables.
- `coliziune gazette sync`, `corpus rebuild`, `corpus index`.

**Delivers first:** the fixture corpus, then the full 2009 Criminal Code base text loaded and indexed.

**Done when:** the Criminal Code as in force on any date since 2009 can be read from the database, every unapplied amendment is listed with a reason, the match rate against snapshots is published, and the daily sync adds new acts without manual steps.

## 2. Bills and amendment parser

Owns draft laws and the parser that turns amendment wording into operations.

**Responsible for**
- Parliament portal client: bill list, details, document download through `/preview`.
- Choosing the best document per bill (editable version first), extraction, OCR fallback.
- The amendment parser (contract 3): rules for the standard formulas, `unparsed` for the rest. Used by both bills and consolidation.
- Change set builder (contract 4): resolving targets against the corpus at the base date, with a new revision when a bill's text changes.
- Manual proposals: `from_edits` (contract 4a edits to operations) and `render` (operations to amendment wording in the official form), with a round-trip test against the parser.
- Database migrations for bill tables.
- `coliziune bills sync`.

**Delivers first:** the change set fixtures, then the parser on the formulas found in real Criminal Code amending laws.

**Done when:** every bill on the portal is stored with its documents, bills amending consolidated codes get change sets, and the parser's automatic share and error rate on a labelled sample are reported.

## 3. MCP tools and checks

Owns how models see the law.

**Responsible for**
- The MCP server (stdio and streamable HTTP) with every tool in contract 5, including `as_of` handling, trimming and version ids in every result.
- Hybrid search: full-text plus semantic, with a simple fusion of the two rankings.
- Deterministic checks (contract 6): broken references, offence category change (art. 16), limitation period change (art. 60), removed safeguards, undefined terms.
- The in-memory fake server over fixtures.
- `coliziune tools serve`.

**Delivers first:** the fake server and `get_provision`, `who_cites`, `search_text` over the fixture corpus.

**Done when:** every tool works against the real database within one second on the demo machine, each check has tests built on real provisions, and the server works with an off-the-shelf MCP client.

## 4. Harness, API and operations

Owns running a review with any model, and the system around it.

**Responsible for**
- Repository scaffold: `pyproject.toml`, `uv`, `ruff`, `pytest`, Docker Compose for Postgres, CI, the `coliziune` CLI root, the `contracts` package from [contracts.md](contracts.md).
- Model registry (contract 8) and model construction with Pydantic AI for each entry.
- The review procedure, both tool-calling paths (native and structured), the tool budget and the grounding guard.
- The three modes: `bare`, `rag`, `harness`.
- Manual proposals and revisions: `POST /proposals`, `POST /proposals/{id}/revisions`, marking reviews of older revisions.
- Review queue (one review at a time on the GPU, manual proposals before overnight bill reviews) and the HTTP API (contract 9): public reads, member tokens for writes, CORS for GitHub Pages and rate limits.
- Members: the `member` table, `coliziune members add`, author recorded on every proposal and revision.
- Scheduler for the daily jobs, run logs, ngrok setup, static JSON export as a demo fallback.
- `coliziune api serve`, `reviews run-queue`.

**What other workstreams can rely on (delivered)**
- **Workstream 1 (corpus).** `config/schedule.yaml` already lists `corpus rebuild --act cp` and `corpus index --changed-only` after `gazette sync`. They are skipped until the commands exist, then run nightly with no other change. Log each run with `coliziune.db.record_run(conn, "<job>")`; it shows in `coliziune ops runs` and `GET /runs`. The next migration number is `0005`.
- **Workstream 2 (bills).** Write change sets only. `reviews queue-bills` queues a review for every bill change set revision without one, and runs nightly after `bills sync`. Proposals' edits are checked with your `amendments.postgres.PostgresText`, and `render` serves `GET /change-sets/{id}/render` and the export.
- **Workstream 3 (tools).** Serve contract 5 over streamable HTTP at `TOOLS_URL`. The connection rules and a working reference server are in contract 5. Point the harness at your server and run `coliziune reviews run --mode harness` to try it end to end. The API's `/provisions` and `/search` endpoints call your tools through the same URL.
- **Workstream 5 (evaluation).** `coliziune.harness.review.run_review(change_set, entry, mode, *, hardware, toolset=None, tool_budget=8)` (`hardware` is `registry.hardware`) returns a contract 7 `ReviewResult` with usage (tokens, tool calls, seconds) and grounding counts. Register models in `config/models.yaml`. The `fake-native` and `fake-structured` entries run the whole pipeline without a GPU. `ModelUnavailable` and `ToolServerUnavailable` mean "start the server", not a wrong answer.
- **UI.** Contract 9 is the API, served at `/api/v1` with live docs at `/api/v1/docs`. Reads are public; writes send `Authorization: Bearer <member token>` (`coliziune members add`). Through ngrok, send `ngrok-skip-browser-warning: 1` on every request. The offline fallback is the static export in contract 9: base + path + `.json`.

**Delivers first:** the scaffold and contracts package on day one, then the fake model and a `bare` mode review end to end.

**Done when:** one command runs a review in each mode with any registered model, the API serves bills and reviews through the tunnel, and the daily jobs run unattended.

## 5. Evaluation

Owns the evidence: the numbers that show the harness works and keeps working across models.

**Responsible for**
- The golden set (contract 10): cases derived by script from the reference graph, amendment history and the art. 16 and art. 60 rules, plus cases from real adopted bills; a person checks a sample.
- The benchmark runner: models by modes by cases, resumable, results stored per run.
- Metrics computed by script: provision recall and precision, invalid citation rate, check correctness, latency, tokens, peak memory, tokenizer efficiency on Romanian legal text.
- Model selection: which small models and which large reference model, with LM Studio settings pinned.
- The benchmark report in `docs/benchmark.md`, with the hardware it ran on.
- `coliziune bench run`.

**Delivers first:** the smoke golden set and a runner that scores fixture reviews.

**Done when:** the full matrix runs with one command, the report shows harness against bare and rag for at least three small models and one large model, and every number can be reproduced from stored runs.

## Shared rules

- Python 3.12, `uv`, `ruff` for lint and format, `pytest`, type hints everywhere.
- Each workstream keeps its code in its own folders and imports others only through `coliziune.contracts` and the database. The harness reaches tools only through MCP, never by import.
- Every pull request follows [CONTRIBUTING.md](../CONTRIBUTING.md): small, one concern, squash merged.
- Secrets (ngrok token, member tokens) live in `.env`, never in git. `.env.example` lists them.
