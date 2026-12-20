# Evaluation

How we show that OpenLex works, by how much, and at what cost. Every number in the final report must come from a script that anyone with this repository, the stored runs and the named hardware can run again. Owner: workstream 5.

## What we claim and how we test it

| # | Claim | Test |
|---|---|---|
| C1 | The harness makes a small model much better at reviewing draft laws | Same small model in `bare`, `rag` and `harness` modes on the same cases |
| C2 | A small model with the harness comes close to a much larger model without it | Small models in `harness` against the large reference model in `bare` and `rag` |
| C3 | The gain does not depend on one model | C1 repeated on at least three small models from different families; we report the spread |
| C4 | The harness removes invented citations | Invalid citation rate per model and mode |
| C5 | It runs on hardware a Moldovan institution can own | Latency, memory and energy per review on the named machine |
| C6 | Romanian costs more tokens; we measure how much | Tokens per word for each model's tokenizer on the same legal texts |

If a claim fails, the report says so. A claim we cannot back with numbers is dropped from the presentation.

## The matrix

| Axis | Values |
|---|---|
| Small models | At least three open-weight models from different families that fit the demo machine, quantised (for example 4-bit). Candidates are picked by a short smoke run; the final list and exact files are pinned in `config/models.yaml` |
| Reference model | One much larger open-weight model, run in `bare` and `rag` only. It may run on borrowed hardware; that hardware is reported separately |
| Modes | `bare`: the change set and the task, no tools. `rag`: plus top-k retrieved chunks. `harness`: the full procedure with MCP tools |
| Cases | The golden set, split into `dev` and `test` |

The `bare` mode of the large model is "a general model given the same task without our tools", the baseline the challenge asks us to beat.

## Golden set

Built by script from our own data, so expected answers are facts, not opinions. A person checks a random sample of each task type and records the result in `checked_by`.

| Task | How cases are built | Expected answer |
|---|---|---|
| `affected_provisions` | Take a provision, change it; the expected affected set is every provision that cites it (reference graph) plus the provisions it cites that define its terms | Provision ids |
| `broken_reference` | Repeal or renumber a provision that others cite | A `broken_reference` finding on each citing provision |
| `category_change` | Change a maximum penalty across a threshold of Criminal Code art. 16 | A `category_change` finding with the new category |
| `limitation_change` | Same change, checked against art. 60 periods | A `limitation_change` finding |
| `real_bills` | Real bills later adopted: the amending act and the provisions it touched are known from the Monitorul | Provision ids changed by the adopted law |
| `question` | Factual questions on the law in force ("Ce pedeapsă prevede art. 326 alin. (1)?") | The provision ids the answer must cite |

Rules:

- **Split.** Cases are split into `dev` (for tuning prompts and the procedure) and `test` (run only for the report). The split is fixed by case id hash and committed before tuning starts.
- **No distillation.** No closed model writes cases, answers or labels. No model is trained on the golden set.
- **Date.** Every case names its `base_date`, so it stays valid when the law changes.
- **Size.** Target: 150 test cases, at least 20 per task type.

### First version, as built

`bench/golden/main.jsonl` (70 cases: 54 `test`, 16 `dev`) comes from `coliziune bench build-golden`, a seeded script over a committed corpus snapshot, `bench/corpus/cp.sql` (the Criminal Code republished in 2009 plus the amending laws consolidated so far, written by `coliziune bench export-corpus`). Every case changes one provision as of 2026-12-19:

| Tag | Change | Expected |
|---|---|---|
| `repeal_cited` | Repeal a provision others cite (reference table) | `broken_reference` on it; citing provisions in `affected` |
| `dangling_citation` | Reword a citation to point to a provision the corpus does not have | `broken_reference` on the changed provision |
| `penalty_category` | Move the maximum prison term across an art. 16 threshold | `category_change` and `limitation_change` on it |
| `penalty_same_category` | Change the maximum within its art. 16 category | Nothing (clean) |
| `repeal_uncited` | Repeal an article nothing cites, by reference or by number | Nothing (clean) |

Half the text changes are `substitute` operations (the model sees the old and new words), half `replace` (it sees only the new text). The penalty reader of the builder is its own, independent of the rule-based checks. The set is smaller than the target because a harness review takes about a minute on the demo GPU; `affected_provisions`, `real_bills` and `question` cases are not built yet. No person has checked a sample yet.

`bench/golden/smoke.jsonl` holds five smoke cases on the corpus fixture `tests/fixtures/corpus/cp-sample.sql`, built by `uv run python -m coliziune.bench.smoke` (see `bench/golden/README.md`); they prove the pipeline end to end, they are not an evaluation.

Scoring decisions (`coliziune.bench.scoring`, one module for both sets): findings are matched on kind and target, for all three rule-labelled kinds (broken reference, category change, limitation change) on every case whose task is one of them, plus the kinds of its expected findings. The generators label those kinds completely, so a broken reference reported on a penalty case is a false alarm and naming the same kind on every case does not score; unlabelled kinds (undefined terms, conflicts) neither reward nor punish; a target matches the expected provision, a unit inside it or the unit around it; F1 is micro-averaged over cases. The false alarm rate is the share of clean cases with a finding of their kinds. Per case, a correct empty answer scores 1 for precision and recall and a false alarm 0 for precision. `affected_provisions` and `question` cases are scored on provision ids. Each case runs once per model and mode for now, not three times (`--repeats 3` does it).

The tool server serves the change set of every case (`tools serve --benchmark`), as it serves a stored bill in production, so in harness mode the review also holds the findings of `run_checks` (broken references, offence category, art. 16, limitation period, art. 60, undefined terms, removed safeguards). Those checks are the same for every model; the report rescores harness reviews on rule check findings and on model findings separately, so the part no model choice can change is visible. Since the broken references check (#49) the rules also cover `repeal_cited` and `dangling_citation` cases, so the model-only rows are the fair comparison between models.

## Metrics

All computed by script from stored results; no model grades another model.

| Metric | Definition |
|---|---|
| Recall | Expected provision ids found / expected provision ids |
| Precision | Correct provision ids / provision ids reported |
| F1 | Harmonic mean of the two; the headline number per model and mode |
| Finding accuracy | For check-type tasks: right kind on the right target |
| Invalid citation rate | Citations that do not exist in the corpus, or exist but were not retrieved in this run, / all citations. Measured before the grounding guard, so the guard does not hide the model's behaviour. As built: in bare and rag modes a citation counts as invalid when it is malformed or not a version in the corpus; in harness mode every citation the guard rejected counts as invalid too, even when it exists, the stricter reading. The rate left in the delivered review is reported separately |
| False alarm rate | Clean cases (no expected finding) with a scored finding / clean cases |
| Dropped findings | Findings removed by the grounding guard, per review |
| Latency | Seconds per review, median and 90th percentile |
| Tokens | Tokens in and out per review |
| Peak memory | GPU and system memory during the run |
| Energy | Watt-hours per review, from the GPU power reading (`nvidia-smi`, sampled every 250 ms during the review) |
| Tokenizer efficiency | Tokens per word on a fixed sample of Romanian legal text, per tokenizer, compared with an English legal text of similar length |

Results are reported with 95% confidence intervals from bootstrapping over cases.

## Fairness

- The same task text, case order, temperature (0.1), context limit, output format and cap on answer length (4096 tokens, `MAX_OUTPUT_TOKENS`) for every model in a mode.
- The same embedding model and index for `rag` and `harness`, whatever the chat model.
- No per-model prompt tuning. Per-model settings are limited to what `config/models.yaml` allows (endpoint, tool calling mode, context).
- Models that fail to produce valid output count as failures, not as missing data.
- Each case runs three times per model and mode; we report the mean and the spread.

## Cost

The comparison is with what a reviewer has today: reading the bill and searching the laws by hand, or sending the text to a foreign hosted model.

| Item | How we get the number |
|---|---|
| Hardware | Price of the demo machine (or its rental price per month), named in the report |
| Energy per review | Measured, times the local electricity price |
| Reviews per day | Measured throughput of the queue on the demo machine |
| Hosted model alternative | Tokens per review times a published price of a hosted model of similar size, as a reference only. We never send data to it |
| Time saved | Not claimed as a number unless we time real reviewers; otherwise only described |

## Reproducibility

- `coliziune bench run --models a,b,c --modes bare,rag,harness --split test` runs the matrix. Runs are resumable: each review is appended to `results.jsonl` as it ends, failures included (a review the model could not finish is scored as a failure, not dropped); an outage of the model or tool server stops the run, and the same command resumes it. The split is fixed by the SHA-256 of the case id modulo 5 (0 is `dev`) and written to `{set}.split.tsv`; the smoke set is development-only and runs with `--split all`. By default it starts an in-memory tool server over `bench/corpus/cp.sql` (its `search_semantic` ranks by letter trigrams). For the tool server of production, with bge-m3 embeddings, load the snapshot into a scratch database and point the run at it:

  ```
  docker exec -i xmas-hackathon-db-1 createdb -U coliziune coliziune_bench
  DATABASE_URL=postgresql://coliziune:coliziune@127.0.0.1:5432/coliziune_bench uv run coliziune db migrate
  docker exec -i xmas-hackathon-db-1 psql -U coliziune -d coliziune_bench < bench/corpus/cp.sql
  # with DATABASE_URL as above and EMBEDDINGS_URL / EMBEDDINGS_MODEL naming the bge-m3 server
  uv run coliziune corpus index --act cp
  # in its own terminal; --benchmark serves the case change sets (never the expected answers) for run_checks
  uv run coliziune tools serve --benchmark bench/golden/main.jsonl --http 8791
  uv run coliziune bench run --models a,b --tools-url http://127.0.0.1:8791/mcp --run-id NAME
  ```
- Each run stores `bench/runs/{run_id}/`: results, the model registry, the golden set hash, the corpus snapshot date, the git commit and the hardware description.
- `coliziune bench report {run_id}` produces the tables and charts in `docs/benchmark.md` from stored results only.
- Model files are named with their exact source and quantisation, so others can download the same weights.
- `coliziune bench run --quick --models a,b --tools-url URL` is the demo preset: the test split cut to four cases with expected findings and two clean cases, picked by the SHA-256 order of their ids (`--subset 4,2`, fixed before any run), bare, rag and harness, into `bench/runs/quick/`; it then writes `docs/benchmark.md` and its charts and prints the headline table. Load one model at a time and run it once per model (the run adds models). Every run records its wall time in `meta.json`.
- Two machines can share a matrix: `--shard-count 2 --shard-index 0` on one and `--shard-index 1` on the other give disjoint case shards; `coliziune bench report RUN_A RUN_B` joins them and refuses runs of another golden set, split, corpus or tool budget, or repeated trials. On a Postgres corpus, `coliziune bench snapshot` prints a fingerprint of the corpus and index, and `bench run --verify-corpus` stores it in `meta.json` and refuses a run during which it changed. Load one chat model at a time and keep the embedding model, context and index fixed for every model compared.

## Report

`docs/benchmark.md`, regenerated from stored runs:

1. Hardware and software versions.
2. Headline: F1 per model and mode, with intervals (C1, C2, C3).
3. Invalid citation rate per model and mode (C4).
4. Latency, memory, energy and throughput (C5).
5. Tokenizer efficiency (C6).
6. Failures: examples where the harness did worse, with an explanation.
7. Limits: what the golden set does not cover.
