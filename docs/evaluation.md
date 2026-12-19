# Evaluation

How we show that Coliziune works, by how much, and at what cost. Every number in the final report must come from a script that anyone with this repository, the stored runs and the named hardware can run again. Owner: workstream 5.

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

## Metrics

All computed by script from stored results; no model grades another model.

| Metric | Definition |
|---|---|
| Recall | Expected provision ids found / expected provision ids |
| Precision | Correct provision ids / provision ids reported |
| F1 | Harmonic mean of the two; the headline number per model and mode |
| Finding accuracy | For check-type tasks: right kind on the right target |
| Invalid citation rate | Citations that do not exist in the corpus, or exist but were not retrieved in this run, / all citations. Measured before the grounding guard, so the guard does not hide the model's behaviour |
| Dropped findings | Findings removed by the grounding guard, per review |
| Latency | Seconds per review, median and 90th percentile |
| Tokens | Tokens in and out per review |
| Peak memory | GPU and system memory during the run |
| Energy | Watt-hours per review, from the GPU power reading |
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

- `coliziune bench run --models a,b,c --modes bare,rag,harness --split test` runs the matrix. Runs are resumable.
- Each run stores `bench/runs/{run_id}/`: results, the model registry, the golden set hash, the corpus snapshot date, the git commit and the hardware description.
- `coliziune bench report {run_id}` produces the tables and charts in `docs/benchmark.md` from stored results only.
- Model files are named with their exact source and quantisation, so others can download the same weights.

## Report

`docs/benchmark.md`, regenerated from stored runs:

1. Hardware and software versions.
2. Headline: F1 per model and mode, with intervals (C1, C2, C3).
3. Invalid citation rate per model and mode (C4).
4. Latency, memory, energy and throughput (C5).
5. Tokenizer efficiency (C6).
6. Failures: examples where the harness did worse, with an explanation.
7. Limits: what the golden set does not cover.

### Running the matrix now

Start a dedicated MCP server with the exact golden set mounted as an in-memory change-set overlay. This does not write to the corpus or the live proposal register, and expected answers never enter the tools. Keep the regular MCP server on port 8765.

```sh
uv run coliziune tools serve --benchmark bench/golden/smoke.jsonl --http 8767
```

Then, from another terminal with the local model loaded:

```sh
TOOLS_URL=http://127.0.0.1:8767/mcp uv run coliziune bench run \
  --models qwen3-4b-2507-q4-structured --modes bare,rag,harness \
  --golden bench/golden/smoke.jsonl --split smoke --repeats 3 \
  --corpus-snapshot <local-snapshot-id> --run-id qwen-smoke
uv run coliziune bench report qwen-smoke
```

For an engineering check without model weights, add `--fake` to the dedicated MCP server, use `uv run coliziune models fake`, and select `fake-native,fake-structured` instead of the real model. This runs 90 trials but is not a real-model benchmark. Use the fixture's SHA-256 for the corpus snapshot identifier. For the held-out benchmark, replace the golden path with the validated full dataset and select `--split test`. Split membership is fixed by SHA-256 of case id modulo 5 (0 is dev, other values test). Smoke cases are excluded from dev/test.

Resume by running the same command from the same checkout with the same settings and run id. The runner stores one atomic record per trial, preserving invalid-output failures; infrastructure outages leave remaining trials pending. The manifest pins the golden bytes, registry, case order, mode order, repetitions, corpus snapshot identifier, Git revision and runner platform. Use a clean checkout and frozen corpus; the snapshot identifier is supplied by the operator, not independently verified. Use separate run ids on each hardware worker; assign distinct model ids to workers to avoid repeated model loads. Do not run two writers against the same run directory. The report provides case-bootstrap F1 intervals, latency and token usage; independent invalid-citation auditing, memory, power, tokenizer and cost measurements still require implementation or instrumentation.

### Parallel local workers without extra model memory

Start with one chat model resident per machine. Keep the same embedding model, fixed context and corpus index for the RAG/harness comparison. Do not run the live review queue while benchmarking on a memory-constrained machine. Loading multiple chat models simultaneously is unnecessary and risks changing latency and memory measurements. After measuring a candidate, unload it and load the next; resume or start a separate run with the appropriate registry entry. A quick smoke run is only a feasibility gate; all test cases and repetitions remain mandatory.

1. On both machines, sync to the same clean Git commit, use their own registry file via `MODEL_REGISTRY`, and start Postgres plus the embedding endpoint. Verify `uv run coliziune models check --model <registry-id>` reports the selected local chat endpoint. Registry hardware descriptions must match the actual machine.
2. Run `uv run coliziune bench snapshot` on both after copying the same corpus/index. Compare the complete fingerprint, not only the counts. It covers exactly the legal acts, provisions, versions, references and indexed text/embedding vectors, without reading proposals, accounts or credentials. Keep the corpus frozen for the entire benchmark; fingerprint it again after the run. The embedding endpoint and weights should also match the index creation settings.
3. Start dedicated MCP tools with the same golden file on both. Assign distinct models to machines or split one model across them: specify `--shard-count 2 --shard-index 0` on the first and `--shard-count 2 --shard-index 1` on the second, with distinct `--run-id` and the exact matching `--corpus-snapshot` fingerprint plus `--verify-corpus` for real Postgres workers. The shards are disjoint and together cover the full selected split. Keep repetitions at 3 for final evaluation. Different models should each use the full split unless their own case shards are also distributed.
4. Copy only the completed run directories to the evaluation machine (not to public GitHub). Run `uv run coliziune bench compare bench/runs/mac-worker bench/runs/pc-worker`. It rejects mismatched manifests and duplicate trials, reports incomplete groups, and keeps each worker's latency separate from cross-device F1. It does not claim equal hardware performance or independently verify the fingerprint provided by workers.

For a quick first calibration, use `--split smoke --repeats 1` for five cases across all three modes; this is only a feasibility gate (15 trials per model), not a substitute for the required held-out matrix. On a memory-constrained GPU use the same pinned quantized file and common context limit on both workers. If it does not fit, unload the other chat models; if a common lower context is required, declare a new benchmark configuration and rerun all compared models rather than changing one mid-run.
