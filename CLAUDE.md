# Project Instructions for AI Agents

This file provides instructions and context for AI coding agents working on this project.

<!-- BEGIN BEADS INTEGRATION v:1 profile:minimal hash:cdcea925 -->
## Beads Issue Tracker

This project uses **bd (beads)** for issue tracking. Run `bd prime` to see full workflow context and commands.

### Quick Reference

```bash
bd ready              # Find available work
bd show <id>          # View issue details
bd update <id> --claim  # Claim work
bd close <id>         # Complete work
```

### Rules

- Use `bd` for ALL task tracking — do NOT use TodoWrite, TaskCreate, or markdown TODO lists
- Run `bd prime` for detailed command reference and session close protocol
- Use `bd remember` for durable project facts — not per-tool memory files, which fragment across accounts; keep per-operator preferences in your harness's own memory

**Architecture in one line:** issues live in a local Dolt DB; sync uses `refs/dolt/data` on your git remote; `.beads/issues.jsonl` is a passive export. See https://github.com/gastownhall/beads/blob/main/docs/core-concepts/sync-concepts.md for details and anti-patterns.

## Agent Context Profiles

The managed Beads block is task-tracking guidance, not permission to override repository, user, or orchestrator instructions.

- **Conservative (default)**: Use `bd` for task tracking. Do not run git commits, git pushes, or Dolt remote sync unless explicitly asked. At handoff, report changed files, validation, and suggested next commands.
- **Minimal**: Keep tool instruction files as pointers to `bd prime`; use the same conservative git policy unless active instructions say otherwise.
- **Team-maintainer**: Only when the repository explicitly opts in, agents may close beads, run quality gates, commit, and push as part of session close. A current "do not commit" or "do not push" instruction still wins.

## Session Completion

This protocol applies when ending a Beads implementation workflow. It is subordinate to explicit user, repository, and orchestrator instructions.

1. **File issues for remaining work** - Create beads for anything that needs follow-up
2. **Run quality gates** (if code changed) - Tests, linters, builds
3. **Update issue status** - Close finished work, update in-progress items
4. **Handle git/sync by active profile**:
   ```bash
   # Conservative/minimal/default: report status and proposed commands; wait for approval.
   git status

   # Team-maintainer opt-in only, unless current instructions forbid it:
   git pull --rebase
   git push
   git status
   ```
5. **Hand off** - Summarize changes, validation, issue status, and any blocked sync/commit/push step

**Critical rules:**
- Explicit user or orchestrator instructions override this Beads block.
- Do not commit or push without clear authority from the active profile or the current user request.
- If a required sync or push is blocked, stop and report the exact command and error.
<!-- END BEADS INTEGRATION -->


## Layout

One self-contained project per blog post, under `posts/`. There is no project at the repository root and no shared uv workspace.

- `posts/01-audit-agent`: the first post. Its five `part-*` branches are linked from the live post, so never rewrite or delete them.
- `posts/02-fix-pins`: the second post. Started as a copy of the first, one commit per step.
- `posts/03-read-a-run`: the third post. `flawed.py` and `exercise.py` are wrong on purpose, so don't fix them. Everything runs offline in a lab.
- `posts/04-review-team`: the fourth post. `plain.py` is the unchecked starting point on purpose. `tests/integration/test_sdk_facts.py` tests the SDK itself: run it first after raising a pin.
- `posts/05-serve-many-users`: the fifth post. A FastAPI service. `starting_point.py` is wrong on purpose. `api.py` must not use `from __future__ import annotations`. Its `test_sdk_facts.py` tests the SDK itself.
- `posts/06-failure-modes`: the sixth post. `tests/scripts.py` plays agents that fail on purpose, and `--without` switches a guard off on purpose. `tests/integration/test_sdk_facts.py` tests the SDK itself.
- `posts/07-record-and-replay`: the seventh post. Post 6's agent plus `src/runlog`, which knows nothing about packages and must not import `dep_doctor`. `tests/kept` is a recorded run: after raising an SDK pin, make it again with `uv run python -m tests.rerecord`. `tests/integration/test_sdk_facts.py` tests the SDK itself.
- `posts/08-long-runs`: the eighth post and a hands-on lesson on claude-agent-sdk 0.2.205. `src/long_runs/answers/step_0.py` is wrong on purpose, and each `step_N.py` holds that step's change and nothing more, so a fix usually goes into several of them. `tests/test_the_checks_have_teeth.py` keeps the steps apart. `src/long_runs/further/` is the post's own part: `resume_only.py` is wrong on purpose, and the two others are step 6 with more in it, so a fix to step 6 goes there too. The learner's copy is `workbench/`, which is ignored by git. Its `test_sdk_facts.py` tests the SDK itself.
- `posts/09-skills-that-load`: the ninth post and a hands-on lesson on claude-agent-sdk 0.2.205. Each `src/skills_that_load/answers/step_N/` is a whole agent with its skills (`agent.py`, `skills/`, `.claude-plugin/`). `step_0` is wrong on purpose, and each step holds its own change and nothing more, so a fix usually goes into several of them. `tests/test_the_checks_have_teeth.py` keeps the steps apart. `LIMIT_USD` and `LIMIT_DAYS` in `jobs.py` must match every `limits.json`. `src/skills_that_load/further/` is the post's own part: `step_7` and `step_8` are step 6 with more in it, so a fix to step 6 goes there too, and `parcels_plugin` is a careless plugin on purpose.
- `posts/10-tools-that-work`: the tenth post and a hands-on lesson on claude-agent-sdk 0.2.205. `src/tools_that_work/answers/step_0.py` is wrong on purpose, and each `step_N.py` holds that step's change and nothing more, so a fix usually goes into several of them. `tests/test_the_checks_have_teeth.py` keeps the steps apart. `agent.py` and its prompt are the same for every step, because every repair has to come from the tools. Its `test_sdk_facts.py` tests the SDK itself. `src/tools_that_work/further/` is the post's own part: `step_7.py` puts 48 tools of a building behind tool search, and `step_8.py` is step 6 for a slow booking system, so a fix to step 6 goes there too. Its `book_once` must never cancel a booking that is on its way. `further/building.py` has careless names on purpose.
- `posts/11-approvals-that-can-wait`: a hands-on lesson on claude-agent-sdk 0.2.205, without a blog post so far. `src/approvals_that_wait/answers/step_0.py` can't wait, and each `step_N.py` holds that step's change and nothing more, so a fix usually goes into several of them. `tests/test_the_checks_have_teeth.py` keeps the steps apart. `bank.py` and `book.py` have bad habits on purpose, which the lesson relies on. Its `test_sdk_facts.py` tests the SDK itself.
- Each folder has its own exact pins, `uv.lock`, README and `docs/architecture.md`. Folders never import from each other.

## Build & Test

Run from the post's folder, for example `cd posts/01-audit-agent`:

```bash
uv sync --frozen
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest -m "not live"
```

Tests marked `live` call the real Claude API and cost money. Never run them without being asked. Tests marked `network` (post 2) are free but install packages from PyPI.

## Conventions

- Configuration goes through the post's one pydantic-settings `Settings` object. Never read or write environment variables directly.
- Swappable parts sit behind a `typing.Protocol`.
- Fake secrets contain `FAKEFAKEFAKE`.
- `docs/architecture.md` cites code as `path::line`. Update the numbers when the code moves.
