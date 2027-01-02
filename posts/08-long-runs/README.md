# Post 8: long runs that forget their rules

A hands-on lesson in which you take an AI agent that breaks its own rules in a long run, and fix it in six small steps. It is for Python developers who already know the basics of the Claude Agent SDK. **Written for claude-agent-sdk 0.2.205.**

## Why this exists

An AI agent works within a limited memory. When a job runs long, the conversation is replaced by a summary of itself, and whatever the summary leaves out is gone. That can be the one rule that mattered: "never delete anything under legal hold". The agent goes on, breaks the rule, and reports success.

Short demos never show this, and a good summary hides it most of the time. This folder makes it happen every time, on your own machine and for free, so that you can see the damage, repair it, and prove that the repair holds. What you learn is where each kind of knowledge has to live so that an agent can't lose it.

This folder is the code behind the eighth post in the series, [Long runs that forget: keep a Claude agent's rules where no summary can lose them](https://seanreed1111.github.io/blog/claude-agent-sdk-long-runs-that-forget/). The [repository's README](../../README.md) lists the others.

## Tech stack at a glance

| Technology | Version | Why |
|---|---|---|
| Python | 3.12+ | Tested on 3.12, 3.13 and 3.14 |
| [claude-agent-sdk](https://pypi.org/project/claude-agent-sdk/) | **0.2.205** | The subject: its hooks, its system prompt and its compaction. Bundles the Claude Code CLI 2.1.358 |
| pydantic / pydantic-settings | 2.14.4 / 2.17.0 | All configuration in one object, read once at startup |
| anyio | 4.17.0 | The async runtime |
| uv | 0.14.0 | Installs, locks and runs everything |
| pytest | 9.2.0 | The checks after each step, offline and free |
| ruff / mypy | 0.17.8 / 2.5.0 | Lint, format and strict type checks |

Exact pins are in [`pyproject.toml`](pyproject.toml) and [`uv.lock`](uv.lock).

## How it works

You start from a broken agent and change one file. After each step, a check plays whole jobs with your code and tells you what is still missing.

```mermaid
flowchart LR
    Y["workbench/cleaner.py<br/>your code"] --> C["the real Claude Code CLI"]
    C <--> M["a scripted model<br/>with a bad summary"]
    C --> D[("an in-memory shared drive")]
    D --> K{"lesson check N"}
    M --> K
    K -- "what is missing" --> Y
```

| Step | What gets lost | Where it has to live |
|---|---|---|
| 1 | You don't even notice | The run's report |
| 2 | The house rules | The system prompt |
| 3 | What the person says during the run | Your program, put back after each summary |
| 4 | What is already done | The system of record, put back as well |
| 5 | Findings that nobody planned for | The summary, with your instructions |
| 6 | A rule that the model reads and breaks | Code that refuses the call |

Two more things are built and shown, without steps for you to do: how the job survives a restart of your program, and what to do when there is more to put back than a hook can add.

**[Start the lesson](docs/lesson-long-runs-that-forget.md).** [docs/architecture.md](docs/architecture.md) explains the finished agent and the lab, with code references.

## Setup and usage

You need [uv](https://docs.astral.sh/uv/) 0.14.0. You don't need an API key. The commands are for WSL on Windows, and work on Linux and macOS too.

```bash
git clone https://github.com/seanreed1111/claude-agent-sdk-walkthrough
cd claude-agent-sdk-walkthrough/posts/08-long-runs
uv sync

uv run lesson start      # your copy of the broken agent, in workbench/cleaner.py
uv run lesson run        # what it says, and what it really did
uv run lesson check 1    # is step 1 done?
uv run lesson answer 1   # what step 1 changes in the finished code
uv run lesson steps      # all finished steps, side by side
uv run lesson further restart   # your program dies in the middle of the job
uv run lesson further limit     # more to put back than a hook can add
```

The finished agent, `src/long_runs/answers/step_6.py`, also works with the real API. That costs money. Its settings use the `LONG_RUNS_` prefix:

| Variable | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | not set | Your key. Without it the bundled CLI uses its own login |
| `LONG_RUNS_MODEL` | `claude-sonnet-5-5` | A full model name |
| `LONG_RUNS_MAX_TURNS` | `100` | Turn limit for one run |
| `LONG_RUNS_MAX_BUDGET_USD` | `3.00` | One run ends once it has spent more than this |

## Testing

```bash
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest                              # offline: no key, nothing leaves your machine
uv run pytest tests/test_sdk_facts.py      # what the SDK itself does. Run it after raising the pin
```

The tests also play the checks on every finished step. Each one has to pass its own step and fail the next, so a check that always passes would be found.

The model is scripted, and its summary is bad on purpose. So these tests show what the SDK and the CLI do, and that your code holds on a bad day. They can't show how often a real model has one, and that hasn't been measured. One opt-in test plays the main job with the real model. It hasn't been run yet, and can cost up to $3.00 plus one response:

```bash
LONG_RUNS_TESTS_USE_LIVE_API=true uv run pytest -m live -s
```

CI runs lint, types and the offline tests on Python 3.12, 3.13 and 3.14, plus zizmor and gitleaks for the whole repository. Fake secrets contain `FAKEFAKEFAKE`.

## License

[MIT](LICENSE)
