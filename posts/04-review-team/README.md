# Post 4: a supervisor and its specialists

`dep-doctor review` tells a Python team which outdated dependencies they can upgrade now, which need a code change first, and which to leave alone until someone looks. A small team of AI agents does the reading. It is a teaching example for developers learning the Claude Agent SDK for Python.

## Why this exists

Deciding whether an upgrade is safe means combining three jobs: reading security notices, reading release notes, and searching your own code for whatever changed. Each is slow, and the answer only comes from putting them together.

Splitting that work between several AI agents is the easy part. The hard part is trust. If one agent misreads something, fails quietly or makes up a file name, the others build on it. In this example every hand-off is checked by ordinary code, an agent that can't finish has to say why, and one that disappears is recorded as missing. The final advice can never be bolder than the reports behind it.

This folder is the code behind the fourth post in the series. The [repository's README](../../README.md) lists the others.

## Tech stack at a glance

| Technology | Version | Why |
|---|---|---|
| Python | 3.12+ | Type parameters and `match` keep the contracts short; tested on 3.12, 3.13 and 3.14 |
| [claude-agent-sdk](https://pypi.org/project/claude-agent-sdk/) | 0.2.200 | Runs the supervisor, the subagents and the hooks; bundles the Claude Code CLI 2.1.353 |
| pydantic / pydantic-settings | 2.14.4 / 2.16.4 | Every message between agents is a model, and all configuration is one object read at startup |
| httpx2 | 2.18.1 | Async HTTP for PyPI and the changelogs on GitHub |
| packaging | 26.4 | Reads and compares version numbers the way pip does |
| anyio | 4.16.0 | Runs specialists side by side, with time limits |
| uv | 0.14.0 | Installs, locks and runs everything |
| pytest | 9.2.0 | Offline tests against the real CLI, plus opt-in live tests |
| ruff / mypy | 0.17.8 / 2.5.0 | Lint, format and strict type checks |

Exact pins are in [`pyproject.toml`](pyproject.toml) and [`uv.lock`](uv.lock).

## How it works

```mermaid
flowchart TB
    P[outdated pins] --> S[supervisor]
    S -- "assignment, checked" --> D[(desk: the program's record)]
    D -- "complete task" --> SEC[security] & CH[changes] & US[usage]
    SEC & CH & US -- "report or failure, checked" --> D
    D -- "outcome, or 'lost'" --> S
    S -- "review, checked against the desk" --> R[advice per package]
```

Each specialist has one job and only the tools for it: `security` reads advisories, `changes` reads changelogs, and `usage` reads the project's code to find lines that a breaking change affects.

There are three ways to lead the team, and they share the same contracts:

| `--supervisor` | Who decides what to do next | Where the contract is enforced |
|---|---|---|
| `subagents` (default) | an agent, with the SDK's subagents | hooks around every hand-off, [`handoffs.py`](src/dep_doctor/handoffs.py) |
| `tools` | an agent, whose tools are the specialists | tool input schemas and structured output, [`team.py`](src/dep_doctor/team.py) |
| `python` | ordinary Python code | function arguments and structured output, [`team.py`](src/dep_doctor/team.py) |

`--supervisor plain` runs the starting point of the post: one subagent, plain text, no checks. [docs/architecture.md](docs/architecture.md) covers every piece with code references.

## Setup

You need [uv](https://docs.astral.sh/uv/) 0.14.0 and a Claude API key (or a logged-in Claude Code account). The commands are for Linux, macOS or WSL on Windows.

```bash
git clone https://github.com/seanreed1111/claude-agent-sdk-walkthrough
cd claude-agent-sdk-walkthrough/posts/04-review-team
uv sync
export ANTHROPIC_API_KEY=...        # or put it in a gitignored .env file here
```

Settings use the `DEP_DOCTOR_` prefix:

| Variable | Default | What it does |
|---|---|---|
| `DEP_DOCTOR_MODEL` | `claude-sonnet-5-5` | Model for the supervisor |
| `DEP_DOCTOR_SPECIALIST_MODEL` | `claude-sonnet-5-5` | Model for the specialists |
| `DEP_DOCTOR_MAX_TRIES` | `3` | Rejected reports per task, rejected final answers per run, and refused calls in a row per specialist (times the number of packages) |
| `DEP_DOCTOR_MAX_TURNS` | `12` | Turn limit for the supervisor |
| `DEP_DOCTOR_SPECIALIST_MAX_TURNS` | `12` | Turn limit for one specialist on one task |
| `DEP_DOCTOR_MAX_BUDGET_USD` | `1.00` | Spending limit for the supervisor's run, subagents included |
| `DEP_DOCTOR_SPECIALIST_MAX_BUDGET_USD` | `0.25` | `tools` and `python`: limit for one specialist's run |
| `DEP_DOCTOR_SPECIALIST_TIMEOUT_SECONDS` | `300` | `tools` and `python`: time limit for one specialist |
| `DEP_DOCTOR_MAX_PARALLEL` | `4` | `tools` and `python`: specialists at work at once |

With `tools` and `python`, no new specialist starts once the specialists together have spent `DEP_DOCTOR_MAX_BUDGET_USD`. With `tools`, the supervisor's own run has that limit a second time.

## Usage

```bash
# List the outdated pins. Asks PyPI, never calls Claude.
uv run dep-doctor review examples/order-emails --dry-run

# Review them. Costs money: every specialist makes its own requests.
uv run dep-doctor review examples/order-emails
uv run dep-doctor review examples/order-emails --supervisor python
```

`review` only reads. It looks at pins written as `name==version` in `[project].dependencies`, and at changelogs on GitHub that have one section per version. It exits with 1 when the supervisor gave no usable review; the advice then comes from the reports on file.

## Testing

```bash
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest            # offline: no key, nothing leaves your machine
```

The offline tests start the real Claude Code CLI. [`tests/scripted_api.py`](tests/scripted_api.py) stands in for the Claude API on localhost and plays a scripted model, so subagents, hooks and schema checks are the real ones. [`tests/integration/test_sdk_facts.py`](tests/integration/test_sdk_facts.py) pins down the SDK behavior this design depends on. What a scripted model can't show is how well a real one delegates.

The live tests use the real model and are opt-in. This one leads with subagents and stops once it has spent $1.00, plus whatever answers are being written at that moment:

```bash
DEP_DOCTOR_TESTS_USE_LIVE_API=true uv run pytest -m live -k subagents -s
```

CI runs lint, types and the offline tests on Python 3.12, 3.13 and 3.14, plus zizmor and gitleaks. Fake secrets contain `FAKEFAKEFAKE`.

## License

[MIT](LICENSE)
