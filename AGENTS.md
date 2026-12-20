# AGENTS.md

> Project map for AI agents. Keep it current when the structure changes.

## Project Overview
OpenLex reviews Moldovan draft laws with a small open model on local hardware, grounded by our own corpus and MCP tools. See `.ai-factory/DESCRIPTION.md`.

## Tech Stack
- **Programming language:** Python 3.12 (uv)
- **Agent framework:** Pydantic AI
- **Database:** Postgres 16 with pgvector and unaccent
- **API:** FastAPI
- **Tools protocol:** MCP

## Project Structure
```
src/coliziune/      # One package, one module per area (see .ai-factory/ARCHITECTURE.md)
ui/                 # Romanian React app, esbuild, Node tests (docs/ui.md)
db/migrations/      # SQL migrations
config/models.yaml  # Model registry
bench/golden/       # Golden benchmark cases
tests/fixtures/     # Shared fixtures for parallel work
docs/               # System design: architecture, data pipeline, contracts, workstreams
.ai-factory/        # AI Factory context: description, architecture, roadmap, rules
.claude/            # AI Factory skills and agents for Claude Code
.github/            # Issue and PR templates, CI workflows
```

## Key Entry Points
| File | Purpose |
|------|---------|
| `src/coliziune/cli.py` | `coliziune` command line: sources, corpus, reviews, API, ops (`uv run coliziune --help`) |
| `src/coliziune/contracts/` | Shared data formats: ids, change sets, reviews, model registry |
| `docs/contracts.md` | Source of truth for interfaces; `contracts/` implements them |

## Documentation
| Document | Path | Description |
|----------|------|-------------|
| README | README.md | Project summary and document index |
| Architecture | docs/architecture.md | System view and key decisions |
| Data pipeline | docs/data-pipeline.md | Sources, stages, consolidation, daily jobs |
| Contracts | docs/contracts.md | Ids, schema, JSON formats, MCP tools, HTTP API |
| Evaluation | docs/evaluation.md | Benchmark claims, golden set, metrics, reproducibility |
| Challenge | docs/challenge.md | Must haves and guiding questions answered |
| Workstreams | docs/workstreams.md | Ownership and deliverables per person |
| Contributing | CONTRIBUTING.md | Branches, commits, pull requests |

## AI Context Files
| File | Purpose |
|------|---------|
| AGENTS.md | This project map |
| .ai-factory/DESCRIPTION.md | Product and stack description |
| .ai-factory/ARCHITECTURE.md | Code structure and dependency rules |
| .ai-factory/ROADMAP.md | Milestones |
| .ai-factory/rules/base.md | Coding conventions |
| CLAUDE.md | Points Claude Code to this file |

## Agent Rules
- Run shell commands one at a time instead of chaining with `&&` when one may fail.
  - Wrong: `git checkout main && git pull`
  - Right: first `git checkout main`, then `git pull origin main`
- Follow CONTRIBUTING.md: branch per issue, Conventional Commits, squash merge.
- Never add AI co-author trailers to commits or AI attribution footers to pull requests.
- Never use the em dash; use a plain hyphen.
- Change `docs/contracts.md` only in a pull request that names the affected workstream owners.
