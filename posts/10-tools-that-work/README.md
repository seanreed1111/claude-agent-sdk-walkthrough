# Post 10: tools the model uses well

A hands-on lesson in which you take an AI agent whose tools all work and are still used wrongly, and fix the tools in six small steps. It is for Python developers who already know the basics of the Claude Agent SDK. **Written for claude-agent-sdk 0.2.205.**

## Why this exists

An AI agent acts through tools: small functions that look something up, book something or send something. When it does the wrong thing, people usually rewrite its instructions. Often the cause is the tool. It doesn't say how a date should be written, it answers with a page of data and the agent sees only the top, or it reports an error that means nothing to anyone but its author. Then the agent books the wrong day, books twice, or charges the wrong person, and reports that all went well.

This folder makes that happen every time, on your own machine and for free, so that you can see the damage, repair it, and prove that the repair holds. What you learn is how to look at your own tools the way the AI sees them, which mistakes better words prevent, and which ones only code can rule out.

The blog post [Tools the model uses well](https://seanreed1111.github.io/blog/claude-agent-sdk-tools-the-model-uses-well/) shows the finished code and goes two steps further. The [repository's README](../../README.md) lists the other posts.

## Tech stack at a glance

| Technology | Version | Why |
|---|---|---|
| Python | 3.12+ | Tested on 3.12, 3.13 and 3.14 |
| [claude-agent-sdk](https://pypi.org/project/claude-agent-sdk/) | **0.2.205** | The subject: its custom tools, their inputs, errors and limits. Bundles the Claude Code CLI 2.1.358 |
| pydantic / pydantic-settings | 2.14.4 / 2.17.0 | Describes and checks the inputs of the tools. All configuration in one object, read once at startup |
| anyio | 4.17.0 | The async runtime |
| uv | 0.14.0 | Installs, locks and runs everything |
| pytest | 9.2.0 | The checks after each step, offline and free |
| ruff / mypy | 0.17.8 / 2.5.0 | Lint, format and strict type checks |

Exact pins are in [`pyproject.toml`](pyproject.toml) and [`uv.lock`](uv.lock).

## How it works

An agent books rooms in a shared office. You get its three tools, and change nothing but them. After each step, a check plays whole jobs with your version and tells you what is still missing.

```mermaid
flowchart LR
    Y["workbench/tools.py<br/>your tools"] --> C["the real Claude Code CLI"]
    C <--> M["a scripted model that<br/>isn't very bright"]
    C --> D[("an in-memory booking system")]
    D --> K{"lesson check N"}
    M --> K
    K -- "what is missing" --> Y
```

| Step | What goes wrong | What you change |
|---|---|---|
| 1 | April 3 instead of March 4 | The input says which form it wants, and takes nothing else |
| 2 | "422", and the model gives up | Errors that say what to do next |
| 3 | A year of bookings is cut, and nobody notices | An answer to the question, and no more |
| 4 | The model compares times, and misses one | One tool for the question, compared in code |
| 5 | An answer gets lost, and the room is booked twice | The same wish leads to one booking |
| 6 | A sentence in the request decides who pays | The program fills in the member |

**[Start the lesson](docs/lesson-tools-the-model-uses-well.md).** [docs/architecture.md](docs/architecture.md) explains the finished tools and the lab, with code references.

## Setup and usage

You need [uv](https://docs.astral.sh/uv/) 0.14.0. You don't need an API key. The commands are for WSL on Windows, and work on Linux and macOS too.

```bash
git clone https://github.com/seanreed1111/claude-agent-sdk-walkthrough
cd claude-agent-sdk-walkthrough/posts/10-tools-that-work
uv sync

uv run lesson start      # your copy of the careless tools, workbench/tools.py
uv run lesson run        # what the agent says, and what the calendar says
uv run lesson tools      # what the model is told about your tools
uv run lesson check 1    # is step 1 done?
uv run lesson answer 1   # what step 1 changes in the finished code
uv run lesson steps      # all finished steps, side by side
uv run lesson further many-tools    # what the post adds: fifty tools, or slow-tools
```

The agent, `src/tools_that_work/agent.py`, is written to work with the real API too. That costs money, and hasn't been tried yet. Its settings use the `TOOLS_THAT_WORK_` prefix:

| Variable | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | not set | Your key. Without it the bundled CLI uses its own login |
| `TOOLS_THAT_WORK_MODEL` | `claude-sonnet-5-5` | A full model name |
| `TOOLS_THAT_WORK_MAX_TURNS` | `60` | Turn limit for one run |
| `TOOLS_THAT_WORK_MAX_BUDGET_USD` | `1.00` | One run ends once it has spent more than this |

## Testing

```bash
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest                              # offline: no key, nothing leaves your machine
uv run pytest tests/test_sdk_facts.py      # what the SDK itself does. Run it after raising the pin
```

The tests also play the checks on every finished step. Each one has to pass its own step and fail the next. And 26 typical mistakes are built into the finished steps one at a time, and a check has to notice each.

The model is scripted. So these tests show what the SDK and the CLI do, and that your tools hold on a bad day. They can't show how often a real model has such a day, and that hasn't been measured. One opt-in test plays the main job with the real model. It hasn't been run yet, and can cost up to $1.00 plus one response:

```bash
TOOLS_THAT_WORK_TESTS_USE_LIVE_API=true uv run pytest -m live -s
```

CI runs lint, types and the offline tests on Python 3.12, 3.13 and 3.14, plus zizmor and gitleaks for the whole repository. Fake secrets contain `FAKEFAKEFAKE`.

## License

[MIT](LICENSE)
