# Project Roadmap

> A small open model on local hardware, with our harness, reviews Moldovan draft laws with grounded citations, and we can prove it with numbers.

## Milestones

- [x] **Repository workflow** - branch and commit rules, templates, squash-only merges, protected main
- [x] **Design** - architecture, data pipeline, contracts, workstreams, ai-factory setup
- [x] **Scaffold and contracts package** - uv project, Docker Compose Postgres, CI, `coliziune` CLI, Pydantic contract models (WS4)
- [ ] **Fixtures** - shared sample corpus, change sets, tool responses, reviews and smoke golden set, so every workstream can build in parallel (all)
- [ ] **Criminal Code base text** - 2009 republication extracted, parsed, linked and indexed (WS1)
- [ ] **Amendment parser** - standard formulas parsed into operations, unparsed share reported (WS2)
- [ ] **Core tools** - MCP server with lookup, citing, search and history over the real corpus (WS3)
- [ ] **First end-to-end review** - one change set reviewed in bare, rag and harness modes with one model (WS4). Done with the fake model and the sample tool server; waiting on a real local model, and on the real tool server (WS3) for real tools
- [ ] **Benchmark runner** - golden set and runner scoring all three modes (WS5)
- [ ] **Consolidated Criminal Code** - amending laws since 2009 replayed, match rate against snapshots published (WS1, WS2)
- [ ] **Bills flow** - daily sync of Parliament bills into change sets and queued reviews (WS2, WS4)
- [ ] **Deterministic checks** - broken references, offence category, limitation period, safeguards, undefined terms (WS3)
- [ ] **Model comparison** - at least three small models and one large reference model across all modes, report in docs (WS5)
- [x] **Daily operations** - scheduler, run logs, static export fallback (WS4)
- [ ] **Demo** - API through ngrok, UI on GitHub Pages, rehearsed live scenario (WS4, all). API, members, queue and static export done (WS4)

## Completed

| Milestone | Date |
|-----------|------|
| Repository workflow | 2026-12-19 |
| Design | 2026-12-19 |
| Scaffold and contracts package | 2026-12-19 |
| Daily operations | 2026-12-19 |
