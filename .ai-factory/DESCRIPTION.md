# Coliziune

## Overview
Coliziune reviews draft laws for the Parliament of the Republic of Moldova with a small open model running on local hardware. Our own scrapers read the Monitorul Oficial and the Parliament portal every day, rebuild consolidated law texts with full version history, and index them for search. A harness gives any OpenAI-compatible model tools (over MCP) to look up the exact provisions it needs, so reviews stay grounded in cited law whichever model runs them. A benchmark compares each model with and without the harness.

Built for the XMAS FAF Hackathon 2026, challenge "Sovereign AI on a budget": it must run on local hardware, serve Moldova, and prove its claims with measurements. No closed-model output is used for training.

## Core Features
- Daily ingestion of the Monitorul Oficial into versioned provisions (laws as in force on any date)
- Daily ingestion of bills from the Parliament portal, parsed into change sets against the law in force
- MCP tool server: provision lookup, citing provisions, full-text and semantic search, history, deterministic legal checks
- Review harness: fixed procedure, bounded tool use, grounding guard, three modes (bare, rag, harness)
- Benchmark across models and modes with script-computed metrics
- HTTP API exposed for the demo through ngrok; UI on GitHub Pages (later milestone)

## Tech Stack
- **Programming language:** Python 3.12, managed with uv
- **Agent framework:** Pydantic AI (OpenAI-compatible models, MCP client, validated outputs)
- **Model server:** LM Studio locally; any OpenAI-compatible server (llama.cpp server, vLLM) works
- **Database:** Postgres 16 with pgvector and unaccent, run with Docker Compose
- **Embeddings:** bge-m3, fixed and independent of the chat model
- **API:** FastAPI
- **Tools protocol:** MCP (official Python SDK)
- **PDF:** PyMuPDF for column-aware extraction, Tesseract for scans
- **Quality:** ruff, pytest

## Architecture
See `.ai-factory/ARCHITECTURE.md` for code structure and dependency rules, and `docs/` for the system design:
- `docs/architecture.md` - system view and key decisions
- `docs/data-pipeline.md` - sources and ingestion
- `docs/contracts.md` - interfaces between parts
- `docs/workstreams.md` - who owns what

## Non-Functional Requirements
- Logging: standard `logging`, level from `LOG_LEVEL`; every job writes a `pipeline_run` row
- Error handling: commands exit non-zero on failure; nothing is guessed silently (unparsed input is recorded with a reason)
- Access: everything is public to read without login; only authorized members propose changes (personal bearer tokens issued by an admin)
- Security: secrets only in `.env`; CORS limited to the GitHub Pages origin; reads rate limited
- Sources: polite crawling, no evasion of bot protection; legal texts only, originals kept for provenance
- Reproducibility: every benchmark number can be recomputed from stored runs, with the hardware recorded
