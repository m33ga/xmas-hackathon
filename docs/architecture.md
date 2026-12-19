# Architecture

Coliziune reviews draft laws for the Parliament of the Republic of Moldova with a small open model running on one local machine. The model does not need to know Moldovan law: a harness gives it tools to look up the exact provisions it needs, so any capable open model can be swapped in and still give grounded answers.

This document is the system view. Details live in:

| Document | Covers |
|---|---|
| [data-pipeline.md](data-pipeline.md) | Official sources, ingestion stages, rebuilding codes from the Monitorul Oficial, daily sync |
| [contracts.md](contracts.md) | Every interface between parts: ids, schema, JSON formats, MCP tools, HTTP API |
| [workstreams.md](workstreams.md) | The five parts of the work, who owns each, what each delivers |
| [../.ai-factory/ARCHITECTURE.md](../.ai-factory/ARCHITECTURE.md) | Code structure and dependency rules |
| [../.ai-factory/ROADMAP.md](../.ai-factory/ROADMAP.md) | Milestones |

## Problem and claim

The challenge asks us to reduce one dependency that keeps Moldova from using AI on its own terms. We reduce two:

1. **Dependency on foreign model providers.** Everything runs on a machine a public institution can own. No request leaves it except the demo tunnel.
2. **Dependency on any single model.** The knowledge lives in our index and our tools, not in model weights. Changing the model is a configuration change.

The claim we must prove with numbers: **a small open model with our harness reviews draft laws markedly better than the same model without it, and comes close to a much larger model without it. The gain holds across several models.**

## Users

- **Authors and committee staff** check a draft before or during committee review: which provisions it changes, what else is affected, where the risks are.
- **The public** sees every bill filed in Parliament, already parsed and reviewed, the day after filing.

Members keep their current workflow: bills are filed on the Parliament portal as today, and our daily job brings them in.

## System overview

```
            official sources                         local machine                                 public
 ┌───────────────────────────┐   daily   ┌──────────────────────────────────────────────┐
 │ Monitorul Oficial (PDF)   │──────────►│ Ingestion (gazette, bills)                   │
 │ Parliament portal (JSON)  │           │   ├─ amendment parser                        │
 └───────────────────────────┘           │   └─ consolidation                           │
                                         │            │                                 │
                                         │            ▼                                 │
                                         │ Postgres: provisions, versions, references, │
                                         │           bills, change sets, full-text,     │
                                         │           pgvector, reviews                  │
                                         │            ▲                                 │
                                         │            │                                 │
                                         │ MCP tool server ◄──── Harness ────► Model    │      ┌──────────────┐
                                         │ (lookups, checks)      │            endpoint │      │ UI on GitHub │
                                         │                        ▼        (LM Studio)  │◄────►│ Pages        │
                                         │                     HTTP API ────────────────┼ngrok─┤              │
                                         │                        ▲                     │      └──────────────┘
                                         │ Benchmark runner ──────┘                     │
                                         └──────────────────────────────────────────────┘
```

## Components

| Component | Responsibility | Owner |
|---|---|---|
| Gazette ingestion and corpus | Fetch the Monitorul, extract and parse acts into provisions, link references, rebuild consolidated codes, build the search index | Workstream 1 |
| Bills ingestion and amendment parser | Fetch bills from the Parliament portal, extract documents, parse amendment instructions into operations, build change sets | Workstream 2 |
| MCP tool server and checks | Expose the corpus to models as tools; run deterministic checks on a change set | Workstream 3 |
| Harness, model gateway and API | Run a review with any model in three modes, enforce grounding, serve results over HTTP, schedule daily jobs | Workstream 4 |
| Evaluation | Golden set, benchmark runner across models and modes, metrics and report | Workstream 5 |
| UI | Read-only views of bills, reviews and law versions | Later milestone |

## Key decisions

| Decision | Choice | Why |
|---|---|---|
| Language | Python 3.12 | Best support for PDF extraction, MCP SDK, Postgres and ML tooling; one language for the whole team |
| Storage | One Postgres 16 with `vector`, `unaccent` and the `romanian` text search configuration | Rows, full-text and vectors in one place; nothing else to run |
| Law source | Our own scrapers of the Monitorul Oficial and the Parliament portal | Official, reachable, no third-party corpus. legis.md blocks automated clients, so codes are rebuilt from the gazette |
| Model access | Any OpenAI-compatible endpoint. LM Studio locally | LM Studio is convenient but closed; llama.cpp server or vLLM can replace it without code changes |
| Agent framework | Pydantic AI for model access, MCP client and validated structured output | It already handles OpenAI-compatible endpoints, MCP and output validation, so we do not hand-write a model gateway. The review procedure, the grounding guard and the three modes stay our own code on top of it, so the harness logic is what the benchmark measures |
| Tool access | MCP server | The same tools work with our harness and with any MCP client, which shows the knowledge is not tied to our code |
| Embeddings | One fixed multilingual model (proposed: bge-m3, 1024 dimensions), run in-process | Retrieval does not change when the chat model changes, so benchmarks compare models fairly |
| Agent style | Fixed review procedure with a bounded number of free tool calls | Small models are unreliable in long free loops; a procedure keeps them on track and is model-independent |
| Grounding | Every finding must cite provision versions the harness actually retrieved | Removes invented citations, the main failure of a model without tools, and makes it measurable |
| No distillation | No closed-model output is used for training. The golden set is evaluation only, and its expected answers are derived from the data | Required by the challenge |

## Review flow

A review takes a change set (from a bill or written by hand) and returns findings.

1. **Load.** The harness loads the change set and the current text of every target provision.
2. **Deterministic checks.** The tool server runs rule-based checks: references to provisions that do not exist, a maximum penalty that moves an offence to another category (Criminal Code art. 16), effects on limitation periods (art. 60), removed safeguards, new undefined terms. These findings are facts, not model output.
3. **Exploration.** For each changed provision the procedure fetches who cites it and the definitions it uses. The model may then make up to a fixed number of extra tool calls (default 8) to look for other affected provisions.
4. **Findings.** The model writes findings in the review result format. Each must cite provision versions retrieved in this run.
5. **Grounding guard.** The harness rejects findings with citations that were not retrieved and asks the model once to fix them. Anything still ungrounded is dropped and counted.
6. **Scoring.** The risk score is computed from finding severities by a fixed formula, never by the model.

### Modes

The same request runs in three modes, so the benchmark can compare them:

| Mode | What the model gets |
|---|---|
| `bare` | The change set text and the task. No tools, no retrieved text |
| `rag` | The same, plus the top-k chunks from hybrid search pasted into the prompt |
| `harness` | The full procedure above with MCP tools |

### Tool calling with any model

The harness talks to models through Pydantic AI (`OpenAIChatModel` with an OpenAI-compatible provider pointed at LM Studio) and reaches our tools as an MCP client. Two ways to call tools:

- **Native**: Pydantic AI passes the MCP tools in the OpenAI `tools` field and runs the tool loop. For models trained for tool use.
- **Structured**: for models without native tool calling. Each step asks the model for one `Action` (call a named tool with arguments, or finish) using Pydantic AI's prompted output, which validates the JSON against the schema and retries on errors. Our harness runs the loop and calls the MCP tool itself.

Both paths go through the same procedure, budget and grounding guard. The mode is set per model in the model registry (see contracts). Final findings are always validated against the review result format.

## Evaluation

| Axis | Values |
|---|---|
| Models | At least three small open models, plus one large open model as a reference. Final list chosen by benchmark |
| Modes | `bare`, `rag`, `harness` |
| Tasks | Affected provisions, broken references, offence category change, limitation period effect, factual questions with citations |

Metrics are computed by script, never by a model:

- Recall and precision of affected provision ids.
- Rate of citations that do not exist or were not retrieved.
- Correctness of deterministic-type findings against expected values.
- Latency, tokens in and out, and peak memory per review on the named hardware.
- Tokens per word of Romanian legal text for each model's tokenizer.

Expected answers come from the data: the reference graph, the amendment history and the rules of art. 16 and art. 60. A person checks a sample. Cases built from real bills that were later adopted use the adopted text as ground truth.

## Deployment

| Piece | Where |
|---|---|
| Postgres, ingestion jobs, MCP server, harness, API | One local PC |
| Models | LM Studio on the same PC, OpenAI-compatible endpoint |
| Public access for the demo | ngrok tunnel to the API only, with an access token and rate limit |
| UI | GitHub Pages, calling the API through the tunnel |
| Fallback | A nightly static JSON export of public bills and reviews published with the UI, so reviewed bills stay viewable if the PC or tunnel is down |

The demo machine, its GPU and memory are to be fixed by the team and written into the benchmark report. Every result is reported with the hardware it ran on.

ngrok, GitHub Pages and LM Studio are demo conveniences. In production an institution would run the API and model server on its own network.

## Risks

| Risk | Mitigation |
|---|---|
| Consolidated texts rebuilt with errors | Replay checked against independent snapshots; accuracy reported |
| Small models call tools badly | Fixed procedure, structured tool-call mode, bounded tool budget |
| Model hallucinates citations | Grounding guard; measured in the benchmark |
| Source sites change | Endpoint tests; failed runs are visible |
| Live demo failure | Pre-built index, pinned model versions, static fallback |
| Single GPU, many requests | Review queue, one review at a time; public bills are reviewed overnight |
