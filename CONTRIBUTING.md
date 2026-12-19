# Contributing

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
| pre-commit + gitleaks | Local secret scanning, whitespace and YAML hygiene, commit message format | Before every local commit |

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
