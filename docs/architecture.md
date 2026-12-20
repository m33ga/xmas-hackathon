# Architecture

OpenLex reviews draft laws for the Parliament of the Republic of Moldova with a small open model running on one local machine. The model does not need to know Moldovan law: a harness gives it tools to look up the exact provisions it needs, so any capable open model can be swapped in and still give grounded answers.

This document is the system view. Details live in:

| Document | Covers |
|---|---|
| [data-pipeline.md](data-pipeline.md) | Official sources, ingestion stages, rebuilding codes from the Monitorul Oficial, daily sync |
| [contracts.md](contracts.md) | Every interface between parts: ids, schema, JSON formats, MCP tools, HTTP API |
| [evaluation.md](evaluation.md) | Benchmark: claims, golden set, metrics, fairness, cost, reproducibility |
| [challenge.md](challenge.md) | How the design meets each must have and guiding question of the challenge |
| [workstreams.md](workstreams.md) | The five parts of the work, who owns each, what each delivers |
| [../.ai-factory/ARCHITECTURE.md](../.ai-factory/ARCHITECTURE.md) | Code structure and dependency rules |
| [../.ai-factory/ROADMAP.md](../.ai-factory/ROADMAP.md) | Milestones |

## Problem and claim

The challenge asks us to reduce one dependency that keeps Moldova from using AI on its own terms. We reduce two:

1. **Dependency on foreign model providers.** Everything runs on a machine a public institution can own. No request leaves it except the demo tunnel.
2. **Dependency on any single model.** The knowledge lives in our index and our tools, not in model weights. Changing the model is a configuration change.

The claim we must prove with numbers: **a small open model with our harness reviews draft laws markedly better than the same model without it, and comes close to a much larger model without it. The gain holds across several models.**

## Users

- **Authorized members** (members of Parliament and committee staff) propose changes in OpenLex and get a review: which provisions a draft changes, what else is affected, where the risks are.
- **The public** sees everything: every bill filed in Parliament, already parsed and reviewed the day after filing, and every proposal members submit in OpenLex, with all its revisions and reviews.

Members keep their current workflow: bills are filed on the Parliament portal as today, and our daily job brings them in.

### Access

Transparency is the default. Only proposing changes needs an account.

| Action | Who |
|---|---|
| Read laws, versions, bills, change sets, proposals, reviews; search | Anyone, without logging in |
| Create a proposal, submit a revision | Authorized members |
| Ask for a review with another model or mode | Authorized members |
| Add or remove members | Administrators |

- Accounts are created by an administrator; there is no self sign-up. Each member gets a personal token; the server stores only its hash.
- Every proposal and revision records its author, and that is public too.
- A submitted proposal is public at once. Edits not yet submitted stay in the member's browser.
- Reviews of bills run automatically; the public cannot start reviews, which protects the single GPU.
- In production, sign-in would move to the institution's identity system (for example MPass, the government sign-in service); the role rules stay the same.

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
| Embeddings | One fixed multilingual model, bge-m3 (1024 dimensions), behind an OpenAI-compatible `/v1/embeddings` endpoint (LM Studio, or the llama.cpp server with its GGUF), used by `coliziune.embeddings` for both chunks and queries | Retrieval does not change when the chat model changes, so benchmarks compare models fairly. In-process bge-m3 would need PyTorch or a hand-made ONNX export; the endpoint keeps the dependencies light and is reached like the chat models |
| Agent style | Fixed review procedure with a bounded number of free tool calls | Small models are unreliable in long free loops; a procedure keeps them on track and is model-independent |
| Grounding | Every finding must cite provision versions the harness actually retrieved | Removes invented citations, the main failure of a model without tools, and makes it measurable |
| No distillation | No closed-model output is used for training. The golden set is evaluation only, and its expected answers are derived from the data | Required by the challenge |

## Review flows

A review always runs on a **change set**: the list of changes a proposal makes to the laws in force (contract 4). A change set can come from two places. After the change set is built, both flows run the same review procedure, are stored the same way and are shown the same way.

```
 Automatic flow                                     Manual flow
 ──────────────                                     ───────────
 bill filed on parlament.md                         person opens provisions in the UI
        │ daily sync-bills                                 │ edits text, adds or repeals units
        ▼                                                  ▼
 best document chosen, text extracted               edits sent to POST /proposals
        │                                                  │
        ▼                                                  ▼
 amendment parser: wording ─► operations            edits ─► operations (no parsing needed)
        │                                                  │
        └──────────────────┬───────────────────────────────┘
                           ▼
              change set (revision n), queued
                           ▼
           review procedure (deterministic checks,
           exploration, grounding guard, score)
                           ▼
           review stored, shown in UI and export
```

### Automatic flow: bills from Parliament

For every bill filed on the Parliament portal. Nobody has to do anything: members file bills as they do today.

1. **Import.** The daily `sync-bills` job finds new bills and bills whose details changed (new document, new status, committee report). See [data-pipeline.md](data-pipeline.md).
2. **Text.** The job picks the best document of the bill ("format editabil" first, the scanned version with OCR only as a fallback) and extracts its text.
3. **Changes.** The amendment parser reads the amendment wording ("La articolul 326, alineatul (1) va avea următorul cuprins: ...") and produces operations against the law in force on the day of the run. Instructions it cannot read go to `unparsed`, with the quote and the reason.
4. **Change set.** Operations and unparsed instructions form revision 1 of the bill's change set. If the bill amends a law we have not consolidated yet, the change set holds only `unparsed` entries and is marked `not_reviewable`: the bill is listed with its documents, but no review is run.
5. **Review.** The change set is queued for a review with the default model in `harness` mode. Reviews of bills run overnight, so the GPU is free for live use during the day. When part of the bill could not be parsed, the review says so, and the findings cover only the parsed part.
6. **Publish.** The bill, its parsed changes and its review appear in the API, the UI and the nightly static export.
7. **Updates.** When a new version of the bill's text is filed, the job builds revision 2 and reviews it. The earlier review stays visible and is marked as made on an older revision. A change of status alone (a committee report, a reading) does not trigger a new review.
8. **Adoption.** When the adopted law is published in the Monitorul Oficial, the gazette sync imports it like any amending act and the consolidated text moves on. The bill is linked to the act through the Monitorul reference from the Parliament portal.

### Manual flow: changes proposed in OpenLex

For authorized members who want to test changes before filing a bill, or to test an alternative to a bill already filed. Anyone can read the proposals and their reviews; only members can write them (see [Access](#access)).

1. **Start.** The member signs in and starts a proposal: a title, an optional purpose, and the date of the law it changes (default: today). They can also start from an existing bill, to modify its changes.
2. **Edit.** They open the provisions to change, from search or by browsing a law, and edit them in plain text. Three kinds of edit:
   - change the text of a unit (an article, a paragraph, a letter, a point);
   - add a new unit after or before an existing one;
   - repeal a unit.

   One proposal can change several provisions in several laws.
3. **Submit.** The UI sends the edits to `POST /proposals` (contract 4a). The server turns the edits into operations directly: an edited unit becomes `replace`, a new unit `insert`, a repealed unit `repeal`. No parsing is needed, so nothing is guessed. Edits that target provisions changed since the chosen date are rejected with the current text, so the person can redo them.
4. **Review.** Revision 1 of the change set is reviewed at once: manual proposals go ahead of the overnight bill reviews in the queue. The person chooses the model; the default is the demo model in `harness` mode.
5. **Read.** The review shows each finding with the provisions it cites, the changes side by side with the text in force, and the risk score.
6. **Revise.** The person changes the edits and submits again, creating revision 2. Each revision gets its own review; earlier reviews stay visible and are marked as made on an older revision.
7. **Export.** Any revision can be rendered as amendment wording in the official form ("La articolul 326, alineatul (1) va avea următorul cuprins: ..."), ready to paste into a bill. The renderer is the inverse of the amendment parser, so parsing the rendered text must give back the same operations. A test checks this.

A manual proposal is not an official document. It is a public draft under the member's name, and OpenLex never files it anywhere.

### Who builds what

| Piece | Workstream |
|---|---|
| Bill import, document choice, amendment parser, change sets from bills | 2 |
| Edits to operations, renderer from operations to amendment wording | 2 |
| Revisions, `POST /proposals`, the review queue with priorities, member accounts and tokens | 4 |
| Public views of bills, proposals and reviews; member sign-in, editor, revision views | UI |
| Linking an adopted bill to its act in the Monitorul | 1 |

## Review procedure

A review takes a change set from either flow and returns findings.

1. **Load.** The harness loads the change set and the current text of every target provision.
2. **Deterministic checks.** The tool server runs rule-based checks: references to provisions that do not exist, a maximum penalty that moves an offence to another category (Criminal Code art. 16), effects on limitation periods (art. 60), removed safeguards, new undefined terms. These findings are facts, not model output.
3. **Exploration.** For each changed provision the procedure fetches who cites it and the definitions it uses. The model may then make up to a fixed number of extra tool calls (default 8) to look for other affected provisions.
4. **Findings.** The model writes findings in the review result format. Each must cite provision versions retrieved in this run.
5. **Grounding guard.** The harness rejects citations that were not retrieved. A retrieved provision cited with another date is resolved to its retrieved version; for the rest the model is asked once to fix them, and a finding it had already grounded is kept either way. Anything still ungrounded is dropped and counted. The prompt and every tool result list the exact version ids the model may cite.
6. **Merge.** Model findings and check findings with the same kind and target are one finding: the richer one, with the citations of both. Every finding that reaches the result cites at least one stored version.
7. **Scoring.** The risk score is computed from finding severities by a fixed formula, never by the model.

### Modes

The same request runs in three modes, so the benchmark can compare them:

| Mode | What the model gets |
|---|---|
| `bare` | The change set text and the task. No tools, no retrieved text. Citations are not enforced: this is the baseline "without harness", and its invented citations are what the benchmark measures |
| `rag` | The same, plus a context retrieved by the harness: the changed provisions in force, the articles the new text cites, the top-k chunks from hybrid search, and, when new text sets a sanction, the provisions on offence category and limitation period. Each item carries its version id; the grounding guard (with its repair turn) keeps only citations of these |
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

The full plan (claims, golden set, fairness rules, cost, reproducibility and report) is in [evaluation.md](evaluation.md).

## Deployment

| Piece | Where |
|---|---|
| Postgres, ingestion jobs, MCP server, harness, API | One local PC |
| Models | LM Studio on the same PC, OpenAI-compatible endpoint |
| Public access for the demo | ngrok tunnel to the API only. Reads are open and rate limited; writes need a member token |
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
