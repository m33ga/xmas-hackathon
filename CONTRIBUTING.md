# Contributing

## Getting Started

You need [uv](https://docs.astral.sh/uv/) and Docker.

```
uv sync
cp .env.example .env
docker compose up -d --wait
uv run coliziune db migrate
uv run pytest                  # unit tests
uv run pytest -m integration   # tests that need Postgres, each run in its own temporary database
```

To run a review without a GPU, start the scripted model and review a change set with it:

```
uv run coliziune models fake            # OpenAI-compatible server on port 1235
uv run coliziune reviews run --change-set tests/harness/change_set.json --model fake-native
```

With LM Studio running, use a model id from `config/models.yaml` instead. [docs/local-setup.md](docs/local-setup.md) sets up a real local model on Windows or macOS (LM Studio, picking a model by GPU memory, the registry entry, `coliziune models check`), then the API, the queue and an ngrok tunnel.

Rag and harness modes also need the MCP tool server at `TOOLS_URL`. `uv run coliziune tools serve --http 8765` serves the corpus in Postgres. It offers every tool of contract 5: `get_provision`, `get_article`, `get_history`, `get_definitions`, `list_acts`, `who_cites`, `search_text`, `search_semantic`, `get_change_set`, `apply_change_set` and `run_checks`. `run_checks` and the change set tools read the change sets stored in Postgres. The searches need `coliziune corpus index` to have run, and `search_semantic` embeds queries with the model at `EMBEDDINGS_URL`. Without Postgres, `--fake` serves the corpus fixture from memory: art. 16, 60, 95, 97 and 326 of the Criminal Code. With `--fake`, the change set tools read `tests/fixtures/changesets/`:

```
uv run coliziune tools serve --fake --http 8765
uv run coliziune reviews run --change-set tests/fixtures/changesets/manual-cp-326-penalty-cut.json --model fake-native --mode rag
uv run coliziune reviews run --change-set tests/fixtures/changesets/manual-cp-326-penalty-cut.json --model fake-structured --mode harness --tool-budget 4
```

`tests/harness/sample_tools.py` is the smaller stand-in the harness tests use.

Stored change sets are reviewed through the queue: `coliziune reviews queue <id>` adds a review (manual proposals first), `coliziune reviews queue-bills` adds the bills not yet reviewed, and `coliziune reviews run-queue` runs them one at a time. If the model or tool server is down, the review stays queued and the command exits 1.

The HTTP API is `uv run coliziune api serve` (docs at http://127.0.0.1:8000/api/v1/docs). Reading is open; writing needs a member token from `uv run coliziune members add --name "Ana"`, printed once, sent as `Authorization: Bearer <token>`.

The daily pipeline is `uv run coliziune ops daily`: the steps in `config/schedule.yaml` run in order as separate commands, with logs in `data/logs/<date>/`. To run it unattended, keep `uv run coliziune ops schedule --at 02:00` running (or schedule `ops daily` with cron or Windows Task Scheduler). `uv run coliziune ops runs` shows the run log.

To reach the API from the internet for the demo, keep `uv run coliziune api serve` and `uv run coliziune ops tunnel` running (needs ngrok with its authtoken configured; set `NGROK_DOMAIN`, `CORS_ORIGINS` and `TRUST_FORWARDED=1` in `.env`). It prints the public URL and checks `/api/v1/health` through it.

Integration tests never touch your data: `tests/conftest.py` creates a uniquely named database (`coliziune_test_...`) on the server `DATABASE_URL` points at, migrates it, runs the session against it and drops it, so two runs at once do not collide. The database user needs the `CREATEDB` right (the Docker and CI user has it).

Tests are packages: shared test data goes in a module such as `tests/<area>/examples.py`, never imported from `conftest.py`.

The code layout and import rules are in [.ai-factory/ARCHITECTURE.md](.ai-factory/ARCHITECTURE.md). New tables go in a new numbered file in `db/migrations/`; never edit a migration that is already on `main`.

## Workflow

We use **trunk-based development**: `main` is the single long-lived branch, and all work happens in short-lived branches merged back through pull requests.

1. Pick or create an issue and assign yourself.
2. Branch off `main` following the naming convention.
3. Commit using Conventional Commits.
4. Open a pull request (the template will guide you) and pass the checks.
5. **Squash and merge**. Merge commits and rebase merges are disabled, and `main` accepts no direct pushes.

## Branch Naming

Branches must match `<type>/<short-description>` (lowercase letters, digits, `.`, `_`, `-`), enforced by CI:

| Type | Used for | Example |
|------|----------|---------|
| `feat` | New functionality | `feat/law-versions` |
| `fix` | Bug fixes | `fix/stale-approvals` |
| `docs` | Documentation only | `docs/review-flow` |
| `chore` | Maintenance, tooling | `chore/repo-workflow` |
| `refactor` | Restructuring with no behavior change | `refactor/risk-rules` |
| `test` | Adding or fixing tests | `test/alignment-score` |
| `ci` | CI changes | `ci/branch-name-check` |
| `perf` / `build` / `revert` | Performance, build system, reverts | `perf/diff-render` |

## Commits

All commit messages and pull request titles follow [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>: <description>

[optional body]
```

Because we squash and merge, the pull request title becomes the commit on `main`.

## Checks

| Check | What it does | When |
|-------|--------------|------|
| Conventional Commits | Validates the pull request title and every commit message | On every pull request |
| Branch Name | Validates the branch naming convention | On every pull request |
| CI: Lint | `ruff check` and `ruff format --check` | On every pull request and push to `main` |
| CI: Tests | Unit tests, integration tests against Postgres with pgvector, a fresh `coliziune db migrate` | On every pull request and push to `main` |
| pre-commit + gitleaks | Local secret scanning, whitespace and YAML hygiene, ruff, commit message format | Before every local commit |

To enable the local hooks once per clone:

```
pre-commit install --hook-type pre-commit --hook-type commit-msg
```

**Never** commit `.env` files, API keys or credentials.

## Working with AI Factory

The repository is set up with [AI Factory](https://github.com/lee-to/ai-factory) for Claude Code. Skills live in `.claude/skills/`, project context in `.ai-factory/`. A typical loop for an issue:

1. `/aif-plan <issue title>` builds a step-by-step plan from the issue, the architecture and the rules.
2. `/aif-implement` carries it out with commits at checkpoints.
3. `/aif-verify` checks completeness, then open the pull request as usual.

Read `docs/contracts.md` before any change that crosses another workstream's boundary. Update `.ai-factory/ROADMAP.md` with `/aif-roadmap` when a milestone is done. To refresh the skills, run `npx ai-factory update`.
