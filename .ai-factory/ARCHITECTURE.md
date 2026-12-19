# Architecture: Structured Modules

## Overview
Coliziune is one Python package split into modules by area of the system: ingestion of each source, the corpus, the amendment parser, bills, the MCP tools, the harness, the API and the benchmark. Each module matches one workstream in `docs/workstreams.md`, so five people can work in parallel with few merge conflicts. Shared data formats live in one `contracts` module, and the database is the main meeting point between modules. This is lighter than a full ports-and-adapters design, which would add ceremony a hackathon team cannot afford, while still keeping clear boundaries. The system view is in `docs/architecture.md`; this file covers code structure only.

## Decision Rationale
- **Pattern/variant:** Structured Modules, Technical Layers inside each module kept minimal (flat modules, split only when they grow)
- **Codebase classification:** Greenfield
- **Project type:** Data pipeline, MCP tool server, model harness and HTTP API for reviewing draft laws
- **Tech stack:** Python 3.12, uv, Pydantic and Pydantic AI, Postgres 16 with pgvector, FastAPI, MCP Python SDK
- **Key factor:** five owners working in parallel, connected by agreed contracts
- **Action organization:** Style 2, unified modules per area
- **Alignment policy:** Not applicable (Greenfield)

## Folder Structure
```
src/coliziune/
├── contracts/            # Shared Pydantic models for every format in docs/contracts.md; ids; act codes
├── db/                   # Connection, query helpers, migration runner
├── sources/
│   ├── monitorul/        # WS1: Monitorul Oficial client and raw store writer
│   └── parlament/        # WS2: Parliament portal client
├── extract/              # WS1: PDF text extraction (column-aware), OCR fallback
├── corpus/               # WS1: segment, parse, normalise, link, consolidate, index
├── amendments/           # WS2: amendment parser (text -> operations)
├── bills/                # WS2: bill sync, document choice, change set builder
├── tools/                # WS3: MCP server, tool implementations
│   └── checks/           # WS3: deterministic checks
├── harness/              # WS4: model registry, procedure, grounding guard, modes
├── api/                  # WS4: FastAPI app, review queue
├── ops/                  # WS4: scheduler, export, run logging
├── bench/                # WS5: runner, metrics, report
├── embeddings.py         # WS1: the one embedding model (bge-m3), for chunks (corpus) and queries (tools)
└── cli.py                # `coliziune` entry point; each area registers its command group
db/migrations/            # SQL migrations, numbered
config/models.yaml        # Model registry
bench/golden/             # Golden cases (jsonl)
bench/runs/               # Benchmark outputs (not committed except summaries)
data/raw/                 # Downloaded originals by sha256 (not committed)
tests/
├── fixtures/             # Shared fixtures (see docs/workstreams.md)
└── <area>/               # Tests mirror src/coliziune/<area>
docs/                     # System design
```

## Dependency Rules
- `contracts` depends on nothing in the project.
- `db` depends only on `contracts`.
- Every other module may depend on `contracts` and `db`.
- `corpus` may call `amendments` (the parser is a pure function). `bills` may call `amendments`.
- `tools` reads the database; it does not import `corpus` or `bills`. It may call `amendments` (a pure parser) to read citations in new text, as `corpus` does.
- `harness` talks to `tools` only through MCP. It never imports `coliziune.tools`. This keeps the tools usable by any MCP client and keeps the harness honest about what a model can see.
- `api` and `ops` may import `harness`.
- `bench` may import `harness` and `contracts`; it never imports `tools` (it measures through the harness).
- `embeddings` depends on nothing in the project; `corpus` and `tools` may import it, so chunks and queries are embedded by the same model.
- No module imports from `bench`, `api` or `ops`.
- Forbidden: circular imports; reaching into another module's private helpers (names starting with `_`); redefining a contract type.

## Layer/Module Communication
- **Through the database:** ingestion modules write; `tools` and `api` read. Table ownership is listed in `docs/contracts.md`.
- **Through contracts:** function inputs and outputs that cross modules are `coliziune.contracts` models.
- **Through MCP:** harness to tools, native or structured tool calls.
- **Through the CLI:** the scheduler runs `coliziune <area> <command>`; no in-process scheduling across areas.

## Key Principles
1. Contracts first: change `docs/contracts.md` and `coliziune.contracts` in the same pull request, reviewed by affected owners.
2. Pure core, thin edges: parsing, normalisation, checks and scoring are pure functions over contract models; network and database code sits at the edges.
3. Nothing is guessed: unparsed input is recorded with a reason.
4. Idempotent jobs: running a sync twice changes nothing.
5. Every finding is grounded: citations must be version ids that the run retrieved.
6. Model-agnostic: no prompt or code path depends on one model; per-model settings live in `config/models.yaml`.

### Code Organization Policy
- Keep entry points (`cli.py`, FastAPI routes, MCP server bootstrap) thin; they call module functions.
- Do not put parsing rules, legal checks or SQL inside route handlers or CLI commands.
- New code follows the structure above.

## Code Examples

A contract model and a pure function that uses it:
```python
# src/coliziune/contracts/amendment.py
from typing import Literal
from pydantic import BaseModel


class AmendmentSource(BaseModel):
    act: str
    unit: str
    quote: str


class AmendmentOp(BaseModel):
    schema_version: Literal[1] = 1
    target: str
    op: Literal["replace", "insert", "repeal", "substitute", "delete_words", "append_words"]
    text: str | None = None
    position: dict[str, str] | None = None
    find: str | None = None
    source: AmendmentSource | None = None  # None for ops built from manual edits
    confidence: Literal["rule", "model", "unparsed"]
```

```python
# src/coliziune/tools/checks/category.py
from coliziune.contracts import Finding, ProvisionVersion


def category_change(
    before: ProvisionVersion, after: ProvisionVersion, art16: ProvisionVersion
) -> Finding | None:
    old, new = max_penalty_years(before.text), max_penalty_years(after.text)
    if old is None or new is None:
        return None
    if offence_category(old) == offence_category(new):
        return None
    return Finding(
        kind="category_change",
        severity="high",
        title="Offence changes category",
        explanation=f"Maximum penalty changes from {old} to {new} years.",
        target=after.provision_id,
        citations=[art16.version_id],
        source="check",
    )
```

The harness reaching tools through MCP, never by import:
```python
# src/coliziune/harness/retrieval.py
from pydantic_ai.mcp import MCPToolset

from coliziune.contracts import SearchHit


async def search(toolset: MCPToolset, query: str, as_of: str) -> list[SearchHit]:
    # The harness calls MCP tools; it never imports coliziune.tools.
    async with toolset:
        raw = await toolset.direct_call_tool("search_text", {"query": query, "as_of": as_of})
    return [SearchHit.model_validate(hit) for hit in raw]
```

## Anti-Patterns
- Importing `coliziune.tools` from the harness to "save a hop": it hides what a model can actually see.
- Defining a dict or model locally that mirrors a contract instead of importing it.
- Fixing an amendment the parser cannot read by guessing the target.
- Letting the model compute the risk score or decide which citations count.
- Prompts or code tuned for one model name.
- Writing to another module's tables.
- Long-running jobs started from API request handlers; use the queue.
