# Post 11: approvals that can take days

A hands-on lesson in which you take an AI agent that asks a person before it pays, and teach it to wait for the answer for days, safely, in six small steps. It is for Python developers who already know the basics of the Claude Agent SDK. **Written for claude-agent-sdk 0.2.205.**

## Why this exists

"Ask a person first" is the usual advice for AI agents that can spend money, send mail or delete something. In a demo the person answers in a second. In a company the answer comes tomorrow. By then the program that asked has been restarted, and the question is lost. Saving the question is the easy part. After that, a yes can be used for the wrong payment, or after the invoice was cancelled, or twice.

This folder makes each of these happen, on your own machine and for free: a played week in an office, with an owner who answers in the evening. You repair them one by one, and a check proves that each repair holds. What you learn is how to put an agent on hold in the middle of an action, and how to make sure that a yes opens exactly one door, once.

It is a lesson in the series, and there's no blog post for it yet. The [repository's README](../../README.md) lists the others.

## Tech stack at a glance

| Technology | Version | Why |
|---|---|---|
| Python | 3.12+ | Tested on 3.12, 3.13 and 3.14 |
| [claude-agent-sdk](https://pypi.org/project/claude-agent-sdk/) | **0.2.205** | The subject: hooks that put a tool call on hold, and sessions that go on later. Bundles the Claude Code CLI 2.1.358 |
| SQLite | part of Python | The approval book. Several programs can use it at once, and it decides who was first |
| pydantic / pydantic-settings | 2.14.4 / 2.17.0 | All configuration in one object, read once at startup |
| anyio | 4.17.0 | The async runtime |
| uv | 0.14.0 | Installs, locks and runs everything |
| pytest | 9.2.0 | The checks after each step, offline and free |
| ruff / mypy | 0.17.8 / 2.5.0 | Lint, format and strict type checks |

Exact pins are in [`pyproject.toml`](pyproject.toml) and [`uv.lock`](uv.lock).

## How it works

An agent pays a small company's invoices, and needs the owner's yes above 500 dollars. You get one file with the part that asks and waits. The lab plays a week with it: mails arrive on Monday, the program is restarted every night, and the owner answers in the evenings. Then a judge compares the invoices with what the bank has paid.

```mermaid
flowchart LR
    Y["workbench/approvals.py<br/>your code"] --> C["the real Claude Code CLI"]
    C <--> M["a scripted model that<br/>isn't very bright"]
    Y <--> B[("approval book")]
    O["a scripted owner"] <--> B
    Y --> D[("an in-memory bank")]
    D --> K{"lesson check N"}
    K -- "what is missing" --> Y
```

| Step | What goes wrong | What you change |
|---|---|---|
| 1 | The machine restarts, and the question is gone | The call waits on disk, and the program ends |
| 2 | A yes for the chairs also pays the desk | A yes counts for one call |
| 3 | The owner says yes, and doesn't see the amount | The question is made from the call |
| 4 | The check breaks, and the payment goes out | Without a clear yes, nothing is paid |
| 5 | The invoice was cancelled after the yes | A last look before the payment, and a yes that runs out |
| 6 | Two copies of the program find the same yes | Only one can take it |

**[Start the lesson](docs/lesson-approvals-that-can-take-days.md).** [docs/architecture.md](docs/architecture.md) explains the finished code and the lab, with code references.

## Setup and usage

You need [uv](https://docs.astral.sh/uv/) 0.14.0. You don't need an API key. The commands are for WSL on Windows, and work on Linux and macOS too.

```bash
git clone https://github.com/seanreed1111/claude-agent-sdk-walkthrough
cd claude-agent-sdk-walkthrough/posts/11-approvals-that-can-wait
uv sync

uv run lesson start      # your copy of the first version, workbench/approvals.py
uv run lesson run        # a week: what the owner was asked, and what the bank has paid
uv run lesson check 1    # is step 1 done?
uv run lesson answer 1   # what step 1 changes in the finished code
uv run lesson steps      # all finished steps, side by side
```

The finished code, `src/approvals_that_wait/answers/step_6.py`, is written to work with the real API too. That costs money, and hasn't been tried yet. Its settings use the `APPROVALS_THAT_WAIT_` prefix:

| Variable | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | not set | Your key. Without it the bundled CLI uses its own login |
| `APPROVALS_THAT_WAIT_MODEL` | `claude-sonnet-5-5` | A full model name |
| `APPROVALS_THAT_WAIT_MAX_TURNS` | `60` | Turn limit for one run |
| `APPROVALS_THAT_WAIT_MAX_BUDGET_USD` | `1.00` | One run ends once it has spent more than this |

## Testing

```bash
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest                              # offline: no key, nothing leaves your machine
uv run pytest tests/test_sdk_facts.py      # what the SDK itself does. Run it after raising the pin
```

The tests also play the checks on every finished step. Each one has to pass its own step and fail the next. And 29 typical mistakes are built into the finished steps one at a time, and a check has to notice each.

The model and the owner are scripted. So these tests show what the SDK and the CLI do, and that your code holds on a bad day. They can't show how a real model reacts to a no or to a late yes. One opt-in test pays one invoice over two days with the real model. It hasn't been run yet. It makes two runs, and each can cost up to $1.00 plus one response:

```bash
APPROVALS_THAT_WAIT_TESTS_USE_LIVE_API=true uv run pytest -m live -s
```

CI runs lint, types and the offline tests on Python 3.12, 3.13 and 3.14, plus zizmor and gitleaks for the whole repository. Fake secrets contain `FAKEFAKEFAKE`.

## License

[MIT](LICENSE)
