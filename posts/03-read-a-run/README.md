# Post 3: read a run

Shows, on your own machine and for free, how a harmless-looking AI agent script can report success, do nothing and leak a secret, and how to fix it. It is a teaching example for developers learning the Claude Agent SDK for Python.

## Why this exists

An AI agent can finish, say "success" and have done nothing. It can also open a file it should never have seen. Often one line of setup code is the cause, and the line looks fine, so it gets through code review.

This folder makes those mistakes visible. It runs a flawed script in a sealed test lab, compares what the script says with what really happened, and then fixes one choice at a time until the story and the facts agree. The checks behind every claim are ordinary automated tests, so you can rerun them when a new version comes out.

This is the code behind the third post in the series. The [repository's README](../../README.md) lists the others.

## Tech stack at a glance

| Technology | Version | Why |
|---|---|---|
| Python | 3.12+ | Modern typing (`Protocol`, `Self`), tested on 3.12, 3.13 and 3.14 |
| [claude-agent-sdk](https://pypi.org/project/claude-agent-sdk/) | 0.2.200 | The subject: its options, permission checks and hooks; bundles the Claude Code CLI 2.1.353 |
| pydantic / pydantic-settings | 2.14.4 / 2.16.4 | The report's schema, and all configuration in one object read once at startup |
| anyio | 4.16.0 | The async runtime |
| uv | 0.14.0 | Installs, locks and runs everything |
| pytest | 9.2.0 | Offline tests, one file per choice, plus one opt-in live test |
| ruff / mypy | 0.17.8 / 2.5.0 | Lint, format and strict type checks; mypy also reviews the flawed script |

Exact pins are in [`pyproject.toml`](pyproject.toml) and [`uv.lock`](uv.lock).

## How it works

```mermaid
flowchart LR
    S["a script: flawed or repaired"] --> L["Lab: temp folders, fake key"]
    L --> C["the real Claude Code CLI"]
    C <--> A["scripted stand-in for the Claude API"]
    A --> F["facts: what was sent, what was written"]
    S --> W["what the script says"]
    W --> D{"do they agree?"}
    F --> D
```

| File | What it is |
|---|---|
| [`flawed.py`](src/read_a_run/flawed.py) | The script under review. **Wrong on purpose. Don't copy from it.** |
| [`repaired.py`](src/read_a_run/repaired.py) | The same job with every choice made on purpose |
| [`steps.py`](src/read_a_run/steps.py) | The way from one to the other, one small function per choice |
| [`lab.py`](src/read_a_run/lab.py) | Where scripts run without reaching your files, key or settings |
| [`exercise.py`](src/read_a_run/exercise.py) | A second flawed script to practise on. Also wrong on purpose |

The two flawed scripts can't do harm by accident. They import the lab's `query()`, which refuses to run outside a lab or on any folder but the lab's own.

[docs/architecture.md](docs/architecture.md) covers every piece with code references.

## Setup and usage

You need [uv](https://docs.astral.sh/uv/) 0.14.0. You don't need an API key. The commands are for Linux, macOS or WSL on Windows.

```bash
git clone https://github.com/seanreed1111/claude-agent-sdk-walkthrough
cd claude-agent-sdk-walkthrough/posts/03-read-a-run
uv sync

uv run read-a-run script     # the flawed script: what it says, and what happened
uv run read-a-run steps      # the same run, with one more choice fixed each time
uv run read-a-run repaired   # the repaired script
uv run read-a-run stuck      # what a turn limit is for
```

`nightly_audit` in `repaired.py` also works with the real API: leave out its `query` argument. That costs money. Its settings use the `READ_A_RUN_` prefix:

| Variable | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | not set | Your key. Without it the bundled CLI uses its own login |
| `READ_A_RUN_MODEL` | `claude-sonnet-5-5` | A full model name |
| `READ_A_RUN_MAX_TURNS` | `20` | Turn limit for one run |
| `READ_A_RUN_MAX_BUDGET_USD` | `0.50` | One run ends once it has spent more than this |

## Testing

```bash
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest                                    # offline: no key, nothing leaves your machine
uv run pytest tests/test_2_which_tools.py -v     # one choice
```

The scripted model decides what "Claude" does, so these tests show what the SDK and the CLI do with a call. They can't show how often a real model would make it. One opt-in test runs the repaired audit with the real model. It makes one run, which ends once it has spent more than $0.50, so it can cost that plus one response:

```bash
READ_A_RUN_TESTS_USE_LIVE_API=true uv run pytest -m live
```

CI runs lint, types and the offline tests on Python 3.12, 3.13 and 3.14, plus zizmor and gitleaks for the whole repository. Fake secrets contain `FAKEFAKEFAKE`.

## License

[MIT](LICENSE)
