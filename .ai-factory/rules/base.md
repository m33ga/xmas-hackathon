# Project Base Rules

> Conventions for all code in this repository. The project starts greenfield; these are agreed rules, not detected ones. Edit as needed.

## Naming Conventions

- Files and modules: `snake_case.py`
- Variables and functions: `snake_case`
- Classes and Pydantic models: `PascalCase`
- Constants: `UPPER_SNAKE_CASE`
- Provision ids follow `docs/contracts.md` section 1 exactly; never build them by hand outside `coliziune.contracts.ids`

## Module Structure

- One package, `src/coliziune/`, one subpackage per workstream area (see `.ai-factory/ARCHITECTURE.md`)
- Shared formats live only in `coliziune.contracts`; never redefine a contract type locally
- Cross-area access goes through `coliziune.contracts` and the database, never through another area's internals
- The harness reaches tools only through MCP, never by importing `coliziune.tools`

## Error Handling

- Raise specific exceptions; never swallow errors with bare `except`
- Input that cannot be parsed (an amendment, a document) is recorded with a reason, never guessed
- CLI commands exit non-zero on failure and record the error in `pipeline_run`

## Control Flow

- Prefer flat, readable control flow over deeply nested conditionals. Use guard clauses, early `return`/`continue`, small named helper methods, or explicit classification logic when they make the code easier to follow. Handle edge cases and irrelevant branches early so the main path stays visible.

## Logging

- Use `logging.getLogger(__name__)`; level from `LOG_LEVEL`
- Log source URLs and ids, never secrets or tokens

## Text

- Store Romanian text normalised: ș and ț with comma below
- Never use the em dash in docs or messages; use a plain hyphen

## Tests

- `pytest`; unit tests use fixtures from `tests/fixtures/` and fakes (tool server, model)
- Tests that need Postgres or a model server are marked `integration` and skipped by default
