# Post 2: an agent that fixes what it finds

`dep-doctor fix` upgrades a Python project's outdated dependencies, proves the project still works, and undoes everything if it doesn't. It is a teaching example for developers learning the Claude Agent SDK for Python.

## Why this exists

Finding outdated dependencies is the easy half. The slow half is upgrading them: some new versions break the project, and someone has to work out which. So the list of known problems grows and nothing gets fixed.

This agent does that second half. It raises the versions the audit flagged, runs the project's own tests, and works out which upgrade broke them. A change stays only if the tests pass. Otherwise the project goes back to exactly how it was. The safety doesn't depend on the AI behaving well: ordinary code checks every edit before it happens and makes the final decision.

This folder is the code behind the second post in the series. The [repository's README](../../README.md) lists the others.

## Tech stack at a glance

| Technology | Version | Why |
|---|---|---|
| Python | 3.12+ | Modern typing (`Protocol`, `match`), tested on 3.12, 3.13 and 3.14 |
| [claude-agent-sdk](https://pypi.org/project/claude-agent-sdk/) | 0.2.200 | Runs the agent loop, the hooks and the file checkpoints; bundles the Claude Code CLI 2.1.353 |
| uv | 0.14.0 | Runs everything here, and resolves and tests the project being fixed |
| packaging | 26.4 | Reads and compares version numbers the way pip does |
| pydantic / pydantic-settings | 2.14.4 / 2.16.4 | Typed data, and all configuration in one object read once at startup |
| httpx2 | 2.18.1 | Async HTTP for the PyPI lookups |
| [mcp](https://pypi.org/project/mcp/) | 2.4.0 | The audit agent's separate OSV server, from post 1 |
| anyio | 4.16.0 | The async runtime, subprocesses and time limits |
| pytest | 9.2.0 | Offline tests, plus opt-in network and live tests |
| ruff / mypy | 0.17.8 / 2.5.0 | Lint, format and strict type checks |

Exact pins are in [`pyproject.toml`](pyproject.toml) and [`uv.lock`](uv.lock).

## How it works

```mermaid
flowchart LR
    R[audit report, JSON] --> P["upgrade plan (versions from PyPI)"]
    P --> A[fixing agent]
    A -- Edit --> G{edit policy}
    G -- "not in the plan" --> A
    G -- ok --> F[pyproject.toml]
    F --> S{pins resolve?}
    S -- no --> A
    A -- finished --> T{project's tests pass?}
    T -- "no, up to 3 times" --> A
    A -- run over --> V{program's verdict}
    V -- proven --> K[changes stay]
    V -- anything else --> B[rolled back]
```

The code was built in four steps, one commit each:

| Step | What it adds | SDK feature |
|---|---|---|
| 1 | Edits, each compared with the plan before it happens | `Edit`, `PreToolUse` hook, `can_use_tool` |
| 2 | Quick feedback when pins don't fit together | `PostToolUse` hook, in-process MCP tool |
| 3 | No finishing while the tests fail | `Stop` hook |
| 4 | A final decision by the program, and rollback | file checkpointing, `rewind_files()` |

[docs/architecture.md](docs/architecture.md) covers every piece with code references. The `audit` and `chat` commands from [post 1](../01-audit-agent) are here too and work as before.

## Setup

You need [uv](https://docs.astral.sh/uv/) 0.14.0 and a Claude API key (or a logged-in Claude Code account). The commands are for Linux, macOS or WSL on Windows.

```bash
git clone https://github.com/seanreed1111/claude-agent-sdk-walkthrough
cd claude-agent-sdk-walkthrough/posts/02-fix-pins
uv sync
export ANTHROPIC_API_KEY=...        # or put it in a gitignored .env file here
```

Settings use the `DEP_DOCTOR_` prefix. The ones for `fix`:

| Variable | Default | What it does |
|---|---|---|
| `DEP_DOCTOR_MAX_BUDGET_USD` | `0.50` | One run stops once it has spent this much |
| `DEP_DOCTOR_FIX_MAX_TURNS` | `30` | Turn limit for one run |
| `DEP_DOCTOR_FIX_MAX_RETRIES` | `3` | How often failing tests send the agent back |
| `DEP_DOCTOR_FIX_CHECK_TIMEOUT_SECONDS` | `300` | Time limit for one resolver or test run |
| `DEP_DOCTOR_FIX_CHECK_ENV` | `{}` | Extra variables for those runs, as JSON, such as a proxy |

## Usage

`fix` runs the project's tests, so the project's code and its dependencies' code run on your machine, as you. The tests get a copy of the project and an almost empty environment, without your API key, but that is not a sandbox. For a project you don't fully trust, run all of this in a container.

```bash
cp -r examples/order-emails /tmp/order-emails

# Show the plan. Asks PyPI for versions, never calls Claude.
uv run dep-doctor fix /tmp/order-emails --report examples/order-emails-report.json --dry-run

# Fix it. Costs money: stops at DEP_DOCTOR_MAX_BUDGET_USD.
uv run dep-doctor fix /tmp/order-emails --report examples/order-emails-report.json --trust-project-code
```

For your own project, commit your work, then let the audit write the report:

```bash
uv run dep-doctor audit PATH --json report.json
uv run dep-doctor fix PATH --report report.json --trust-project-code
```

`fix` needs pins written as `name==version` in `[project].dependencies`, each in one place only, and tests that pass with `uv run python -m pytest` on the Python that runs `dep-doctor`. It never changes your code. The report for the example was written by hand from public advisory data, so you can try `fix` without paying for an audit.

## Testing

```bash
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest            # offline: no key, nothing leaves your machine
```

The offline tests include the real Claude Code CLI. [`tests/scripted_api.py`](tests/scripted_api.py) stands in for the Claude API on localhost and plays a scripted model, so hooks, permissions and checkpoints are the real ones.

Two more sets are opt-in:

```bash
# The whole fix with real uv, PyPI and pytest, and a scripted model. Free, no key.
DEP_DOCTOR_TESTS_USE_NETWORK=true uv run pytest -m network -s

# The real model. The run stops once it has spent $0.50.
DEP_DOCTOR_TESTS_USE_LIVE_API=true uv run pytest -m live tests/live/test_live_fix.py -s
```

CI runs lint, types and the offline tests on Python 3.12, 3.13 and 3.14, plus zizmor and gitleaks. Fake secrets contain `FAKEFAKEFAKE`.

## License

[MIT](LICENSE)
