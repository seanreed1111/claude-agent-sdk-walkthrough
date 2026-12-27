# Post 6: how agents fail, and how code stops them

`dep-doctor` upgrades a Python project's outdated packages with an AI agent, and shows ten ways such an agent goes wrong, each one happening and then being stopped by ordinary code. It is a teaching example for developers learning the Claude Agent SDK for Python.

## Why this exists

An AI agent that fails rarely says so. It reports that the work is finished when half of it is missing, that the tests passed when they ran before its last change, or it repeats the same step until the money is gone. Researchers have read through many such runs and named the patterns.

This example takes the most common patterns and answers each with a small check in the program around the agent. The program keeps its own record of what was asked, what was changed, what was tested and who approved it. The agent works on a copy, and your project changes only when that record says that everything is done.

This folder is the code behind the sixth post in the series. The [repository's README](../../README.md) lists the others.

## Tech stack at a glance

| Technology | Version | Why |
|---|---|---|
| Python | 3.12+ | Tested on 3.12, 3.13 and 3.14 |
| [claude-agent-sdk](https://pypi.org/project/claude-agent-sdk/) | 0.2.200 | Runs the agent, its reviewer and the hooks; bundles the Claude Code CLI 2.1.353 |
| pydantic / pydantic-settings | 2.14.4 / 2.16.4 | The request, the reports and the verdicts are models, and all configuration is one object read at startup |
| anyio | 4.16.0 | Runs the project's tests with a time limit |
| packaging | 26.4 | Reads pinned versions |
| uv | 0.14.0 | Installs, locks and runs everything, the tests of the upgraded project included |
| pytest | 9.2.0 | Offline tests against the real CLI, plus opt-in tests with real packages and the real model |
| ruff / mypy | 0.17.8 / 2.5.0 | Lint, format and strict type checks |

Exact pins are in [`pyproject.toml`](pyproject.toml) and [`uv.lock`](uv.lock).

## How it works

```mermaid
flowchart TB
    Q["your request"] --> B["brief: the request as data"]
    A["agent"] -- "every step" --> G{"guards"}
    G -- "refused, with a reason" --> A
    G -- "allowed" --> W["a copy of your project"]
    W --> J[("record: changes, tests, reviews")]
    B & J --> O{"anything open?"}
    O -- "yes" --> A
    O -- "no" --> D["your project is changed"]
```

| Guard | The failure it answers |
|---|---|
| `brief` | Changing something nobody asked for |
| `record` | Reporting work that wasn't done, or tests that ran too early |
| `repeats` | Doing the same step again and again, or going back and forth |
| `finish` | Stopping too early, or not stopping |
| `ask` | Assuming an answer instead of asking |
| `review` | Work that nobody else looked at, and objections that get ignored |

[docs/architecture.md](docs/architecture.md) covers every piece with code references.

## Watch a failure, with no API key

You need [uv](https://docs.astral.sh/uv/) 0.14.0. The commands are for Linux, macOS or WSL on Windows.

```bash
git clone https://github.com/seanreed1111/claude-agent-sdk-walkthrough
cd claude-agent-sdk-walkthrough/posts/06-failure-modes
uv sync
uv run python -m tests.show               # lists the failures
uv run python -m tests.show stale-tests   # one failure, without its guard and with it
```

This runs the real Claude Code CLI against a scripted stand-in for the model. It costs nothing.

## Usage

This part needs a Claude API key, and costs up to about $1.00 per run with the defaults.

```bash
export ANTHROPIC_API_KEY=...   # or put it in a gitignored .env file here
uv run dep-doctor fix examples/order-emails --set requests=2.34.2 --set jinja2=3.1.6
```

Name every pin you want to move. It has to be an exact `==` pin in `[project].dependencies`. The rest stays as it is. If the upgrade needs a change in your code, the agent has to ask you, or you decide up front with `--may-edit-code yes` or `no`. With `--unattended`, an open question ends the run and waits for you. `--without GUARD` switches a guard off.

**It runs your project's tests**, on a copy and with your user's rights. Use it on projects you trust. Links and files named like `.env` are left out of the copy, and the program says which.

Settings use the `DEP_DOCTOR_` prefix:

| Variable | Default | What it does |
|---|---|---|
| `DEP_DOCTOR_MODEL` | `claude-sonnet-5-5` | Model for the agent |
| `DEP_DOCTOR_REVIEWER_MODEL` | `claude-sonnet-5-5` | Model for the reviewer |
| `DEP_DOCTOR_MAX_TURNS` | `30` | Turns for the agent |
| `DEP_DOCTOR_REVIEWER_MAX_TURNS` | `12` | Turns for one review |
| `DEP_DOCTOR_MAX_TRIES` | `3` | Reports, refused repeats, reminders and reviews allowed, each |
| `DEP_DOCTOR_MAX_BUDGET_USD` | `1.00` | Spending limit for a run. Checked between replies, so a run can end a little above it |
| `DEP_DOCTOR_TEST_TIMEOUT_SECONDS` | `300` | Time limit for one run of your project's tests |
| `DEP_DOCTOR_TEST_ENV` | `{}` | Extra environment variables for those tests, as JSON |

## Testing

```bash
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest            # offline: no key, nothing leaves your machine
```

[`tests/integration/test_failures.py`](tests/integration/test_failures.py) runs each failure twice, without its guard and with it. [`tests/integration/test_sdk_facts.py`](tests/integration/test_sdk_facts.py) pins down the SDK behavior the guards depend on. What a scripted model can't show is how often a real one fails.

Two more tests are opt-in. The first installs the real packages from PyPI and is free. The second uses the real model, and stops at $1.00 plus whatever answer is being written at that moment:

```bash
DEP_DOCTOR_TESTS_USE_NETWORK=true uv run pytest -m network -s
DEP_DOCTOR_TESTS_USE_LIVE_API=true uv run pytest -m live -s
```

CI runs lint, types and the offline tests on Python 3.12, 3.13 and 3.14, plus zizmor and gitleaks. Fake secrets contain `FAKEFAKEFAKE`.

## License

[MIT](LICENSE)
