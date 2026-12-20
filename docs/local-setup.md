# Local setup

Everything OpenLex needs runs on one machine: a small open model in LM Studio, Postgres in Docker, the MCP tool server, the review queue and the HTTP API. This page gets a fresh Windows PC or Mac from nothing to a real review, then to an API that others can reach.

You need [uv](https://docs.astral.sh/uv/), Docker Desktop and git.

## 1. LM Studio

Install LM Studio from the official source only.

| | Windows | macOS (Apple Silicon) |
|---|---|---|
| Install | `winget install --id ElementLabs.LMStudio -e` or the installer from https://lmstudio.ai | `brew install --cask lm-studio` or the `.dmg` from https://lmstudio.ai |
| Start once | Open LM Studio from the Start menu, then close the window | Open LM Studio from Applications, then close the window |
| CLI | `%USERPROFILE%\.lmstudio\bin\lms.exe` | `~/.lmstudio/bin/lms` |

The first start creates `~/.lmstudio` and downloads the inference runtime (llama.cpp for your GPU; MLX too on a Mac). Then put the `lms` CLI on your PATH and open a new terminal:

```
# Windows (PowerShell)
& "$env:LOCALAPPDATA\Programs\LM Studio\resources\app\.webpack\lms.exe" bootstrap -y
# macOS
~/.lmstudio/bin/lms bootstrap
```

Check it: `lms version` and `lms runtime survey` (shows the GPU and how much memory the runtime sees).

## 2. Pick a model

The model must support tool calling and fit in GPU memory (VRAM on a PC, about 70 % of unified memory on a Mac) with room for the context. Prefer a model without a thinking phase, or one whose thinking LM Studio separates from the answer: thinking costs minutes per review on small GPUs.

| GPU memory | Model (LM Studio catalog) | Download | Notes |
|---|---|---|---|
| 6 GB | `qwen/qwen3-4b-2507` @ Q4_K_M | 2.5 GB | Instruct 2507, no thinking. Our reference model on a GTX 1660 Ti |
| 6 GB | `google/gemma-3-4b` @ Q4_K_M | 3.3 GB | Gemma 3 4B Instruct, no thinking; the second benchmark model (`gemma-3-4b-q4-structured`), loaded with `--context-length 16384` |
| 8-12 GB | `qwen/qwen3-8b` @ Q4_K_M | about 5 GB | Thinks by default (not tested here). If thinking makes reviews too slow, turn it off in LM Studio's model settings where offered, never in our prompts (fairness, docs/evaluation.md) |
| 16 GB+ (or a Mac with 16 GB+) | `qwen/qwen3.5-9b` or larger | `lms get --select` shows sizes | On a Mac, try the MLX build (`lms get ... --mlx`) |

The final list is chosen by the benchmark (docs/evaluation.md); any model with tool calling can be registered and compared.

```
lms get qwen/qwen3-4b-2507@q4_k_m --gguf -y   # on a Mac, --mlx for the MLX build
lms ls                                         # the model key to use below
lms load qwen/qwen3-4b-2507 --gpu max --context-length 32768 --parallel 1 -y
lms server start --port 1234
lms ps                                         # what is loaded
curl http://localhost:1234/v1/models           # what the server offers
```

`--parallel 1` because reviews run one at a time; more slots only share the same memory. If the model does not fit with `--gpu max`, lower the context (`--context-length 16384`) or let LM Studio choose (`--auto`). `lms load ... --estimate-only` shows the memory a load needs without loading. LM Studio also loads a downloaded model on its first request (just in time), so `/v1/models` lists every downloaded model, not only loaded ones.

## 3. Register the model

Add an entry to `config/models.yaml` (contract 8 in docs/contracts.md). `model` is the exact id that `GET /v1/models` reports; `id` is our name for it.

```yaml
  - id: qwen3-4b-2507-q4
    endpoint: http://127.0.0.1:1234/v1
    model: qwen/qwen3-4b-2507
    tool_calling: native      # or structured: prompted JSON actions, for models whose tool calls are unreliable
    context: 32768            # the context you load the model with
    temperature: 0.1          # the same for every model (fairness, docs/evaluation.md)
    notes: Q4_K_M GGUF, LM Studio, llama.cpp CUDA
```

Set `default:` to the model this machine should use and `hardware:` to its CPU, GPU, VRAM and RAM. A team member with another model on another machine can keep a local copy of the registry and point `MODEL_REGISTRY` in `.env` at it, so `config/models.yaml` holds only the shared entries.

Then check that the server answers and offers the model:

```
uv run coliziune models check --model qwen3-4b-2507-q4
```

It exits 1 and says what to fix when the server is down or does not offer the model.

## 4. Project, database and tool server

```
uv sync
cp .env.example .env            # Windows PowerShell: Copy-Item .env.example .env
docker compose up -d --wait     # Postgres 16 with pgvector on 127.0.0.1:5432
uv run coliziune db migrate
```

Load the embedding model next to the chat model; search and the corpus index use it (`EMBEDDINGS_URL` and `EMBEDDINGS_MODEL` in `.env` default to LM Studio and the name it gives bge-m3):

```
lms get https://huggingface.co/ggml-org/bge-m3-Q8_0-GGUF -y
lms load text-embedding-bge-m3 --gpu off -y        # on the CPU: the GPU stays free for the chat model
```

On a Mac, or with another server (llama.cpp: `llama-server -m bge-m3-q8_0.gguf --embeddings --port 8081`), point `EMBEDDINGS_URL` at it and set `EMBEDDINGS_MODEL` to the name it expects (`bge-m3` for llama.cpp).

Then fill the corpus once and check that everything answers:

```
uv run coliziune ops bootstrap     # gazette issues, corpus, index (config/bootstrap.yaml); about an hour
uv run coliziune ops check         # db, model, tools, embeddings: exits 1 and says what to fix
```

The corpus is built in three layers: the 2009 republication (MO 72-74/2009), the State Register's consolidated text in force from 2019-01-12 (committed, see "Backup corpus" below), and every amending law published since then, replayed on top. So `ops bootstrap` fetches only the 2009 issue and the issues since 2019-01-12 that hold a law, not the years in between. On the reference PC, 2019-01 to 2022-09 took 11 minutes (166 PDFs) and one later year 26 minutes (83 PDFs, about 0.4 GB); the corpus steps take about 10 minutes and the index about 15. It is safe to stop and run again. From then on `ops daily` (`config/schedule.yaml`) fetches every new issue, rebuilds and indexes the corpus the same way, syncs bills, queues and runs their reviews and writes the static export.

Rag and harness modes need the MCP tool server at `TOOLS_URL` (`.env`), over the corpus in Postgres:

```
uv run coliziune tools serve --http 8765
```

Without a corpus, `uv run coliziune tools serve --fake --http 8765` serves the fixture from memory, and `uv run python tests/harness/sample_tools.py --http 8765` is the smaller stand-in the harness tests use.

## 5. Run a review

```
uv run coliziune reviews run --change-set tests/fixtures/changesets/manual-cp-326-penalty-cut.json --model qwen3-4b-2507-q4 --mode bare
uv run coliziune reviews run --change-set tests/fixtures/changesets/manual-cp-326-penalty-cut.json --model qwen3-4b-2507-q4 --mode rag
uv run coliziune reviews run --change-set tests/fixtures/changesets/manual-cp-326-penalty-cut.json --model qwen3-4b-2507-q4 --mode harness
```

With the sample server, review `tests/harness/change_set.json` instead: the change sets must name provisions the tool server knows.

The result (contract 7) prints as JSON; `--out result.json` also writes it. `usage` holds tokens and seconds, `grounding` how many citations the run retrieved, cited, rejected and dropped. Use `--model qwen3-4b-2507-q4-structured` for the same model through prompted JSON actions instead of OpenAI tool calls.

Measured on the reference PC (i7-9750H, GTX 1660 Ti 6 GB, 32 GB RAM, LM Studio 0.4.31, llama.cpp CUDA), with the sample tool server and `tests/harness/change_set.json` (one high finding comes from its `run_checks`):

| Tool calling | Mode | Findings (check + model) | Risk | Citations cited / rejected / dropped findings | Tool calls | Tokens in / out | Seconds |
|---|---|---|---|---|---|---|---|
| native | bare | 0 + 2 | 51 | 2 / 0 / 0 | 0 | 906 / 426 | 10 |
| native | rag | 0 + 2 | 51 | 6 / 0 / 0 | 2 | 1615 / 860 | 27 |
| native | harness | 1 + 3 | 96 | 6 / 0 / 0 | 10 | 21196 / 5425 | 403 |
| structured | bare | 0 + 2 | 66 | 3 / 0 / 1 | 0 | 833 / 870 | 23 |
| structured | rag | 0 + 3 | 81 | 7 / 0 / 0 | 2 | 1542 / 1082 | 33 |
| structured | harness | 1 + 2 | 81 | 4 / 0 / 0 | 9 | 16574 / 780 | 44 |

With `coliziune tools serve --fake` and `tests/fixtures/changesets/manual-cp-326-penalty-cut.json` (no `run_checks`, so no check findings):

| Tool calling | Mode | Findings | Risk | Citations cited / rejected / dropped findings | Tool calls | Tokens in / out | Seconds |
|---|---|---|---|---|---|---|---|
| structured | bare | 2 | 66 | 3 / 0 / 1 | 0 | 940 / 928 | 24 |
| structured | rag | 4 | 81 | 7 / 0 / 0 | 2 | 1881 / 1293 | 43 |
| structured | harness | 3 | 81 | 6 / 0 / 0 | 6 | 13276 / 1297 | 71 |
| native | harness | 3 | 66 | 8 / 4 / 1 | 8 | 41007 / 7276 | 751 |

One run each, so only a sign of what works, not a benchmark (docs/evaluation.md). In native harness mode this model, once its tool budget is spent, tends to write the review as plain text and then repeat itself until the 4096-token answer cap; the harness then asks it again to answer through the tool, which it does. That is most of the 403 seconds. Structured mode does not run into it, which is why the structured entry is the default in `config/models.yaml`.

## 6. API and review queue

In two more terminals:

```
uv run coliziune api serve                                  # http://127.0.0.1:8000/api/v1/docs
uv run coliziune reviews run-queue --watch 10 --max-priority 0
```

`curl http://127.0.0.1:8000/api/v1/health` reports whether the database and the default model's endpoint answer. `run-queue --watch 10` looks for queued reviews every 10 seconds; `--max-priority 0` runs only manual proposals (by day, leave bills to the nightly run). Writing through the API needs a member token: `uv run coliziune members add --name "Ana"`.

## 7. Share the API with ngrok

To let the UI or teammates reach the API on your machine, tunnel it with [ngrok](https://ngrok.com/download). Use your own ngrok account; the authtoken goes in your ngrok config (`ngrok config add-authtoken ...`), never in the repository.

In `.env`, before `api serve`:

```
TRUST_FORWARDED=1                                   # rate limits per real client (X-Forwarded-For)
CORS_ORIGINS=https://<org>.github.io                # the UI's origin; comma-separated for several
```

Then:

```
uv run coliziune api serve
ngrok http 8000
```

ngrok prints the public `https://....ngrok-free.app` URL; the API is at `<url>/api/v1`. Reading is open to anyone with the URL, writing needs a member token. Stop ngrok when the demo is over.

## Backup corpus

The corpus comes from our gazette pipeline (`gazette sync`) and the State Register snapshot. `corpus rebuild --act cp` alone replays every amending law since 2009 on the 2009 republication; `ops bootstrap` and `ops daily` put the snapshot in between instead. By hand:

```
uv run coliziune corpus import-snapshot --act cp            # on top of the base text, or alone on an empty database
uv run coliziune corpus rebuild --act cp --base-only        # optional: the 2009 base text first, for the history before 2019
uv run coliziune corpus import-snapshot --act cp --replay   # then the laws in force after 2019-01-12 from the stored gazette issues
```

It adds the consolidated text of the Criminal Code as published in the State Register (Registrul de stat al actelor juridice), in force from 2019-01-12, committed in `corpus/snapshots/md-cp/`. Its versions are credited to the act `registru-2019-985` (kind `snapshot`), so they are never mistaken for our own consolidation. `ops bootstrap` and `ops daily` build the corpus this way (base, snapshot, replay): replaying every law since 2009 on the 2009 text instead (`corpus rebuild --act cp`) applied 1,034 of 1,326 operations (78 %) on the reference PC, against 389 of 428 (91 %) for the laws after the snapshot (parser of #66, which reads chained substitutions as separate operations). Running it again replaces only its own versions; it refuses to go under newer versions written by anything else. `--replay` then replays the amending laws in force after the snapshot's day on top of it (replacing earlier replays of those laws); it refuses after a full `corpus rebuild`, whose replay of the laws before 2019 it would overwrite. A later `corpus rebuild` replaces the act and drops the snapshot: import it again afterwards.

## 8. Demo runbook

The whole backend in one terminal, from a machine that went through sections 1 to 4:

```
uv run coliziune ops check                        # everything answers?
uv run coliziune ops seed-demo                    # demo members (tokens print once) and two proposals, reviews queued
uv run coliziune ops up --worker                  # tool server, API, review worker; add --tunnel for ngrok
```

`ops up` starts the tool server (at `TOOLS_URL`), the API on port 8000, the review worker (`reviews run-queue --watch 10 --max-priority 0`: manual proposals only) and, with `--tunnel`, `ops tunnel` with `NGROK_DOMAIN`. Each must answer its health check before the next starts; their logs stream with a name prefix (`tools |`, `api |`, `worker |`, `tunnel |`) and it prints the URLs. Ctrl+C, or any of them exiting, stops all of them. It refuses to start a service whose port is taken: stop the other copy first. Only one machine can hold the ngrok domain at a time.

`ops seed-demo` is safe to run again: it adds only what is missing and never queues a second review of a proposal. It edits the text in force today (the maximum prison term of theft, art. 186, and of influence peddling, art. 326), through the same code as `POST /proposals`. Keep the printed tokens for the live part; `--rotate-tokens` gives the demo members new ones.

The live scenario:

1. Open the UI (GitHub Pages) with the API base set to the tunnel URL; the bills list and the demo proposals load without a login.
2. Open a demo proposal: its change set, the amendment wording (`/render`) and its review with findings, citations and the risk score.
3. As a demo member (token from `seed-demo`), submit a new proposal or a revision; the worker picks its review up within 10 seconds, and the review appears when done (on the reference PC a structured harness review of a real Criminal Code proposal took 4 to 16 minutes; seed the demo the day before so its reviews are done).
4. Switch the model: `POST /reviews` with `{"change_set_id": "...", "model": "<another registry id>"}` queues a second review of the same revision.

If the PC or the tunnel is down, point the UI at the static export instead (`ops export`, contract 9).

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `lms bootstrap`: Cannot find LM Studio installation | Start the LM Studio app once, then run it again |
| `models check`: did not answer GET /models | `lms server start --port 1234`; check `endpoint` in the registry |
| `models check`: does not serve '...' | `lms ls` shows the key; `lms get` it, or fix `model` in the registry |
| A review takes minutes | The model is partly on the CPU (`lms ps`) or thinks a lot: lower the context, pick a smaller or non-thinking model. On a 6 GB GPU a 4B model takes under a minute for a structured harness review, about seven minutes native (see the table above) |
| `error: model ... did not return a valid review` | The model never produced the review shape, or ran into the 4096-token answer cap (`MAX_OUTPUT_TOKENS`, the same for every model). Try `tool_calling: structured`, or another model |
| `error: cannot reach the MCP tool server` | Start the tool server; check `TOOLS_URL` |
| `ops check`: FAIL embeddings | `lms load text-embedding-bge-m3 --gpu off -y`; check `EMBEDDINGS_URL` and `EMBEDDINGS_MODEL` |
| `ops up`: 127.0.0.1:8000 is already in use | Another `api serve` or `ops up` runs; stop it, or `ops up --port 8001` |
| `ops daily`: reviews skipped, needs preflight | The model or the tool server did not answer; `data/logs/<date>/preflight.log` says which |
