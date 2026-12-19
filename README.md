# OpenLex

OpenLex reviews draft laws for the Parliament of the Republic of Moldova with a small open model running on local hardware. Every day it reads the Monitorul Oficial and the Parliament portal, rebuilds the laws in force with their full version history, and turns each new bill into a set of changes against the text in force. A harness gives any open model tools to look up the exact provisions it needs, so each finding cites the law it relies on, whichever model runs it. Members keep filing bills as they do today; reviews appear the next day for authors, committees and the public. A benchmark measures how much the harness improves each model and how close small local models come to much larger ones.

The project was called Coliziune. The code keeps that name for now: the Python package (`src/coliziune`), the `coliziune` command, the database and the MCP server name (`coliziune-tools`).

## Documentation

| Document | Covers |
|---|---|
| [docs/architecture.md](docs/architecture.md) | System view and key decisions |
| [docs/data-pipeline.md](docs/data-pipeline.md) | Official sources and ingestion |
| [docs/contracts.md](docs/contracts.md) | Interfaces between parts |
| [docs/evaluation.md](docs/evaluation.md) | Benchmark plan |
| [docs/challenge.md](docs/challenge.md) | How we meet the challenge |
| [docs/workstreams.md](docs/workstreams.md) | The five parts of the work and their owners |
| [.ai-factory/ROADMAP.md](.ai-factory/ROADMAP.md) | Milestones |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Development workflow |

## Web interface

See [UI setup and GitHub Pages](docs/ui.md) for the Romanian React app in `ui/`, local demo and API configuration.
