# Post 7: log, trace, checkpoint and replay an agent run

`dep-doctor` upgrades a Python project's outdated packages with an AI agent, writes down each run, points out known failures in it, and can play the run again without calling the AI model. It is a teaching example for developers learning the Claude Agent SDK for Python.

## Why this exists

When an ordinary program breaks, a developer runs it again and watches. That doesn't work well with an AI agent: ask the same question twice and it may do something else. And often nothing looks broken. The agent reports success, and the mistake turns up days later.

This example keeps a record of every run. A failed run leaves one clear line that says what went wrong and what to do, even when the agent itself claimed success. The same run can then be played again, step for step, on a copy and without paying for the model. Once the program is repaired, the old failure becomes a test that makes sure it stays that way.

This folder is the code behind the seventh post in the series. The [repository's README](../../README.md) lists the others.

## Tech stack at a glance

| Technology | Version | Why |
|---|---|---|
| Python | 3.12+ | Tested on 3.12, 3.13 and 3.14 |
| [claude-agent-sdk](https://pypi.org/project/claude-agent-sdk/) | 0.2.200 | Runs the agent and the hooks; bundles the Claude Code CLI 2.1.353 |
| FastAPI / uvicorn | 0.168.5 / 0.58.0 | The small local server that plays the recorded answers |
| httpx2 | 2.18.2 | Passes requests on to the real model when a replay goes live |
| pydantic / pydantic-settings | 2.14.4 / 2.16.4 | Every event of a run is a model, and all configuration is one object read at startup |
| anyio / packaging | 4.16.0 / 26.4 | Runs the project's tests with a time limit; reads pinned versions |
| uv | 0.14.0 | Installs, locks and runs everything, the tests of the upgraded project included |
| pytest | 9.2.0 | Offline tests against the real CLI, plus opt-in tests with real packages and the real model |
| ruff / mypy | 0.17.8 / 2.5.0 | Lint, format and strict type checks |

Exact pins are in [`pyproject.toml`](pyproject.toml) and [`uv.lock`](uv.lock).

## How it works

```mermaid
flowchart TB
    A["agent run"] -- "every step" --> E[("record of the run")]
    E --> C{"known failure?"}
    C -- "yes" --> L["error line: what, what to do, how to replay"]
    E -- "files, model answers, test results" --> R["replay on a copy, no model"]
    R --> D["the first difference"]
    E -- "keep" --> T["regression test"]
```

| Layer | The question it answers | Where |
|---|---|---|
| Log | What failed, and what do I do? | `errors.jsonl`, one line per problem |
| Trace | What happened, and in what order? | `events.jsonl`, one line per event |
| Checkpoint | What did the files and the conversation look like at that step? | `runs files`, and the ids the SDK needs to go back |
| Recording | Can I see it happen again? | `calls.jsonl`, each model answer with its place |

The guards from post 6 are still here. [docs/architecture.md](docs/architecture.md) covers every piece with code references. `src/runlog` is the general part and knows nothing about packages. `src/dep_doctor` is the agent.

## Watch it, with no API key

You need [uv](https://docs.astral.sh/uv/) 0.14.0. The commands are for Linux, macOS or WSL on Windows.

```bash
git clone https://github.com/seanreed1111/claude-agent-sdk-walkthrough
cd claude-agent-sdk-walkthrough/posts/07-record-and-replay
uv sync
export DEP_DOCTOR_RUNS_DIR=/tmp/dep-doctor-runs
uv run python -m tests.show stale-tests --into $DEP_DOCTOR_RUNS_DIR   # a run that goes wrong
uv run dep-doctor runs show RUN               # what happened. RUN is the id printed above
uv run dep-doctor runs replay RUN             # the same again
uv run dep-doctor runs replay RUN --enforce   # and with the guards on
```

This runs the real Claude Code CLI against a scripted stand-in for the model. It costs nothing.

## Usage

This part needs a Claude API key, and costs up to about $1.00 per run with the defaults.

```bash
export ANTHROPIC_API_KEY=...   # or put it in a gitignored .env file here
export DEP_DOCTOR_RECORDS_RUNS=true
uv run dep-doctor fix examples/order-emails --set requests=2.34.2 --set jinja2=3.1.6
```

If it succeeds, it changes the example. `git checkout examples` brings it back.

Name every pin you want to move. It has to be an exact `==` pin in `[project].dependencies`. The rest stays as it is. If the upgrade needs a change in your code, the agent has to ask you, or you decide up front with `--may-edit-code yes` or `no`. With `--unattended`, an open question ends the run and waits for you. `--without GUARD` switches a guard off.

**It runs your project's tests**, on a copy and with your user's rights. Use it on projects you trust. Links and files named like `.env` are left out of the copy, and the program says which.

`--observe` lets the guards only write down what they would refuse. Nothing is delivered then.

| Command | What it does |
|---|---|
| `runs show RUN` | Prints the run step by step |
| `runs check RUN` | Looks for known failures again, with today's rules |
| `runs files RUN --at STEP --into FOLDER` | Writes the files as they were after that step |
| `runs replay RUN` | Plays the run again. Needs no key |
| `runs fork RUN --at 0:4` | Plays up to that answer, then asks the live model. Costs money |
| `runs keep RUN --into FOLDER` | Copies the record, so that it can become a test |

**A record holds what the agent read**, so treat it like the project itself. The folder can only be opened by you, known keys are taken out, and old records are deleted. A password in an ordinary sentence would still be in there. The CLI also keeps its own transcript under `~/.claude/projects`, which this program doesn't clean.

Settings use the `DEP_DOCTOR_` prefix:

| Variable | Default | What it does |
|---|---|---|
| `DEP_DOCTOR_RECORDS_RUNS` | `false` | Keep a record of each run |
| `DEP_DOCTOR_RUNS_DIR` | `~/.local/state/dep-doctor/runs` | Where the records are. Never inside the project |
| `DEP_DOCTOR_DELETE_RUNS_AFTER_DAYS` | `14` | Older records are deleted when a new one starts |
| `DEP_DOCTOR_SENDS_TELEMETRY` | `false` | Also send the CLI's OpenTelemetry traces |
| `DEP_DOCTOR_OTLP_ENDPOINT` | `http://localhost:4318` | Where to |
| `DEP_DOCTOR_API_BASE_URL` | `https://api.anthropic.com` | Where a fork sends its live requests |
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

[`tests/integration/test_kept_recording.py`](tests/integration/test_kept_recording.py) is what this project is about: an old failure, played again as a test. The recording is in [`tests/kept`](tests/kept). After raising the SDK's version, `uv run python -m tests.rerecord` makes it again. What a scripted model can't show is how often a real one fails, and no recording was made with a real one yet.

Two more tests are opt-in. The first installs the real packages from PyPI and is free. The second uses the real model, and stops at $1.00 plus whatever answer is being written at that moment:

```bash
DEP_DOCTOR_TESTS_USE_NETWORK=true uv run pytest -m network -s
DEP_DOCTOR_TESTS_USE_LIVE_API=true uv run pytest -m live -s
```

CI runs lint, types and the offline tests on Python 3.12, 3.13 and 3.14, plus zizmor and gitleaks. Fake secrets contain `FAKEFAKEFAKE`.

## License

[MIT](LICENSE)
