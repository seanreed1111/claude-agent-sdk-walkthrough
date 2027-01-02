# claude-agent-sdk-walkthrough

Runnable code for a series of blog posts that build one AI agent, step by step, for developers learning the Claude Agent SDK for Python.

## Why this exists

Most Python projects pin their dependencies and then forget them. Old versions pile up, some of them have published security problems, and checking them by hand is slow, so it rarely happens.

This repository builds an agent, `dep-doctor`, that takes on that chore: first it finds the problems, then it fixes them and proves nothing broke. Posts 1 and 2 each give it a new ability and explain the part of the Claude Agent SDK behind it. Post 3 turns to the reader: how to review an agent script somebody else wrote. Post 4 splits the work between several agents, post 5 opens the agent to many users at once, post 6 shows how agents fail and how code stops them, and post 7 records each run so that a failure can be found, understood and played again. Folders 8 to 11 are lessons to work through yourself, with new examples: an agent that forgets its rules when a run gets long, one that never opens the guidelines it was given, one that books the wrong rooms with tools that all work, and one that loses or misuses a person's yes. Every post's code is here as a complete, tested program that you can run on its own.

## Tech stack at a glance

| Technology | Version | Why |
|---|---|---|
| Python | 3.12+ | Every post is tested on 3.12, 3.13 and 3.14 |
| [claude-agent-sdk](https://pypi.org/project/claude-agent-sdk/) | pinned per post | Runs the agent loop; bundles the Claude Code CLI, so no Node install |
| uv | 0.14.0 | Installs, locks and runs everything |
| pytest | pinned per post | Offline tests that need no API key, plus opt-in live tests |
| ruff / mypy | pinned per post | Lint, format and strict type checks |
| zizmor / gitleaks | 1.33.1 / 8.30.1 | CI checks for workflow security and committed secrets |

Each post's folder has its own `pyproject.toml` with exact versions and its own `uv.lock`, so a new release used in one post never changes another.

## The posts

| Post | Folder | What the agent learns |
|---|---|---|
| 1. [Build a real agent with the Claude Agent SDK for Python, step by step](https://seanreed1111.github.io/blog/claude-agent-sdk-walkthrough/) | [`posts/01-audit-agent`](posts/01-audit-agent) | To read a project's pins, look up new versions and known security problems, and return a checked report |
| 2. [Let a Claude agent fix your dependencies, and undo it when the tests fail](https://seanreed1111.github.io/blog/claude-agent-sdk-fix-dependencies-with-hooks-and-rollback/) | [`posts/02-fix-pins`](posts/02-fix-pins) | To raise outdated pins itself, with every edit checked, the project's tests as the judge, and a rollback when they fail |
| 3. [Read any Claude Agent SDK script: the choices that decide what your agent really does](https://seanreed1111.github.io/blog/claude-agent-sdk-read-any-script/) | [`posts/03-read-a-run`](posts/03-read-a-run) | Nothing new. This one teaches the reader: how to review an agent script, with a flawed audit script to practise on |
| 4. [Lead a team of Claude subagents with contracts they can't ignore](https://seanreed1111.github.io/blog/claude-agent-sdk-supervisor-subagents-and-pydantic-contracts/) | [`posts/04-review-team`](posts/04-review-team) | To lead specialists: typed tasks and reports, failures that come back as data, and a final answer checked against the record |
| 5. [Serve a Claude agent to many users with FastAPI, without mixing them up](https://seanreed1111.github.io/blog/claude-agent-sdk-serve-many-users-with-fastapi/) | [`posts/05-serve-many-users`](posts/05-serve-many-users) | To hold a private, saved conversation with each of many users, behind a web API with limits |
| 6. [Why AI agents fail, and the failures you can stop in code](https://seanreed1111.github.io/blog/why-ai-agents-fail-and-how-to-stop-it-in-code/) | [`posts/06-failure-modes`](posts/06-failure-modes) | To be held to a request, a record and a second opinion: ten common failures, each shown and then stopped |
| 7. [Log, trace, checkpoint and replay a Claude agent run in Python](https://seanreed1111.github.io/blog/claude-agent-sdk-log-trace-checkpoint-and-replay/) | [`posts/07-record-and-replay`](posts/07-record-and-replay) | To leave a record of each run: an error line for every known failure, and a replay that needs no model |
| 8. [Long runs that forget: keep a Claude agent's rules where no summary can lose them](https://seanreed1111.github.io/blog/claude-agent-sdk-long-runs-that-forget/) | [`posts/08-long-runs`](posts/08-long-runs) | A new example, and a hands-on lesson on claude-agent-sdk 0.2.205: an agent forgets its rules in a long run, and the reader fixes it in six checked steps |
| 9. [Skills that really load: make a Claude agent open its guidelines, and prove it](https://seanreed1111.github.io/blog/claude-agent-sdk-skills-that-really-load/) | [`posts/09-skills-that-load`](posts/09-skills-that-load) | A new example, and a hands-on lesson on claude-agent-sdk 0.2.205: an agent never opens its skills and says it did, and the reader fixes it in six checked steps |
| 10. [Tools the model uses well: fix a Claude agent's mistakes where they start](https://seanreed1111.github.io/blog/claude-agent-sdk-tools-the-model-uses-well/) | [`posts/10-tools-that-work`](posts/10-tools-that-work) | A new example, and a hands-on lesson on claude-agent-sdk 0.2.205: an agent books the wrong rooms with tools that all work, and the reader fixes the tools in six checked steps |
| 11. Approvals that can take days (a lesson, no blog post yet) | [`posts/11-approvals-that-can-wait`](posts/11-approvals-that-can-wait) | A new example, and a hands-on lesson on claude-agent-sdk 0.2.205: an agent asks before it pays, the answer comes days later, and the reader makes that safe in six checked steps |

Post 1 also has one branch per part (`part-1-first-agent` to `part-5-validation`), which the post links to. Its folder holds the same code as the last of them.

## How it works

The folders don't share code. A post that builds on an earlier one starts as a copy of its folder, so what a post shows is exactly what its folder runs. The cost is that a bug fix may have to go into more than one folder.

```mermaid
flowchart LR
    B[blog post] --> F["posts/NN-name/"]
    F --> P[pyproject.toml and uv.lock]
    F --> S[src]
    F --> T[tests]
    F --> D[README and docs/architecture.md]
    CI[CI] -- "lint, types, offline tests, Python 3.12 to 3.14" --> F
```

## Setup and usage

You need [uv](https://docs.astral.sh/uv/) 0.14.0. The commands are for Linux, macOS or WSL on Windows.

```bash
git clone https://github.com/seanreed1111/claude-agent-sdk-walkthrough
cd claude-agent-sdk-walkthrough/posts/01-audit-agent
uv sync
uv run dep-doctor audit examples/sample-project --print-options   # no API key needed
```

Run every command from the post's folder. Its README has the full setup, including the three ways to give the agent your Claude API key.

## Testing

From a post's folder:

```bash
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest            # offline: no key, no paid calls
```

CI finds every folder under `posts/` and runs these on Python 3.12, 3.13 and 3.14, plus zizmor and gitleaks for the whole repository. Tests that call the real Claude API are opt-in and never run in CI.

## Contributing notes

- Post 1's branches: fix a bug on the earliest part branch that has it, then run [`scripts/merge-forward.sh`](scripts/merge-forward.sh). It merges the fix through the later parts and prints the command that copies it into `posts/01-audit-agent`. Branches are merged, never rebased, so links to older commits keep working.
- Issues are tracked with [beads](https://github.com/gastownhall/beads) (`bd ready`).
- Fake secrets in tests contain `FAKEFAKEFAKE`, which the gitleaks config allows.

## License

[MIT](LICENSE)
