# Post 5: one agent, many users

`dep-doctor` as a small web service: several people can each hold their own conversation with an AI agent about their own Python project, and nobody sees anybody else's. It is a teaching example for developers learning the Claude Agent SDK for Python.

## Why this exists

An AI agent on your laptop has one user: you. Put the same agent behind a web address and new problems appear that a demo never shows. One customer's conversation can turn up in another's. Two quick messages can overwrite each other. A restart can wipe out every conversation, and one enthusiastic user can spend everybody's budget.

This example builds the service step by step and closes each of those gaps with ordinary code: every conversation belongs to one user, answers one message at a time, is saved in a database, and has a spending limit. An answer that is being streamed stops when its reader leaves. A test proves each of them, without calling a paid model.

This folder is the code behind the fifth post in the series. The [repository's README](../../README.md) lists the others.

## Tech stack at a glance

| Technology | Version | Why |
|---|---|---|
| Python | 3.12+ | Type parameters and type aliases; tested on 3.12, 3.13 and 3.14 |
| [claude-agent-sdk](https://pypi.org/project/claude-agent-sdk/) | 0.2.200 | Runs the agent, its sessions and its hooks; bundles the Claude Code CLI 2.1.353 |
| FastAPI | 0.168.5 | The web API, with server-sent events and dependencies that clean up after themselves |
| uvicorn | 0.58.0 | The web server |
| SQLite | from Python | Conversations, transcripts and the spending ledger, in one file |
| pydantic / pydantic-settings | 2.14.4 / 2.16.4 | Every request, reply and event is a model, and all configuration is one object read at startup |
| httpx2 | 2.18.1 | Async HTTP for PyPI and OSV.dev |
| anyio | 4.16.0 | The task that owns a run, its time limit and its clean stop |
| uv | 0.14.0 | Installs, locks and runs everything |
| pytest | 9.2.0 | Offline tests against the real CLI and a real server, plus one opt-in live test |
| ruff / mypy | 0.17.8 / 2.5.0 | Lint, format and strict type checks |

Exact pins are in [`pyproject.toml`](pyproject.toml) and [`uv.lock`](uv.lock).

## How it works

```mermaid
flowchart TB
    U[user] -- "token, message" --> L{"known user?"}
    L -- "yes" --> C{"your conversation, free, within limits?"}
    C -- "no: 404, 409, 429, 503" --> U
    C -- "yes: claimed" --> A["one agent run for this message"]
    A <--> P["this user's project, read only"]
    A <--> T[("transcripts, per user")]
    A -- "text as it is written" --> U
    A --> S["settle: cost on the ledger, conversation free"]
```

Every message is a run of its own. It resumes the conversation from the database, answers, saves and ends, so nothing has to stay in memory between messages. [docs/architecture.md](docs/architecture.md) covers every piece with code references.

[`starting_point.py`](src/dep_doctor/starting_point.py) is the simplest version, the one the post starts from. It's wrong on purpose.

## Setup

You need [uv](https://docs.astral.sh/uv/) 0.14.0 and a Claude API key. The commands are for Linux, macOS or WSL on Windows. On WSL, keep the folder in the Linux file system and not under `/mnt/c`, because SQLite needs a local disk.

```bash
git clone https://github.com/seanreed1111/claude-agent-sdk-walkthrough
cd claude-agent-sdk-walkthrough/posts/05-serve-many-users
uv sync
export ANTHROPIC_API_KEY=...        # or put both in a gitignored .env file here
export DEP_DOCTOR_DEMO_TOKENS='{"alice": "choose-a-token", "bob": "choose-another"}'
uv run dep-doctor-server
```

**The login is a stand-in.** Fixed tokens in a setting are fine on your own machine and nowhere else. Replace `DemoLogin` in [`login.py`](src/dep_doctor/login.py) before other people use this.

Settings use the `DEP_DOCTOR_` prefix:

| Variable | Default | What it does |
|---|---|---|
| `DEP_DOCTOR_MODEL` | `claude-sonnet-5-5` | Model for the agent |
| `DEP_DOCTOR_MAX_TURNS` | `12` | Turns for one message |
| `DEP_DOCTOR_MAX_BUDGET_USD` | `0.25` | Spending limit for one message. Checked between replies, so a message can end a little above it |
| `DEP_DOCTOR_TURN_TIMEOUT_SECONDS` | `120` | Time limit for one message |
| `DEP_DOCTOR_DAILY_BUDGET_USD` | `1.00` | Spending limit for one user in 24 hours |
| `DEP_DOCTOR_MAX_PARALLEL_PER_USER` | `2` | Messages one user can have in progress |
| `DEP_DOCTOR_MAX_PARALLEL` | `4` | Messages in progress for everybody together |
| `DEP_DOCTOR_WORKSPACES_DIR` | `examples/workspaces` | One folder per user, with that user's projects in it |
| `DEP_DOCTOR_DATABASE_PATH` | `dep-doctor.db` | The SQLite file |
| `DEP_DOCTOR_HOST`, `DEP_DOCTOR_PORT` | `127.0.0.1`, `8000` | Where to listen |

## Usage

In a second terminal. Each message costs money, up to about $0.25 with the defaults.

```bash
TOKEN=choose-a-token
ID=$(curl -s localhost:8000/conversations -H "authorization: Bearer $TOKEN" \
  -H 'content-type: application/json' -d '{"project": "shop"}' | jq -r .id)

# One answer, as JSON
curl -s localhost:8000/conversations/$ID/messages -H "authorization: Bearer $TOKEN" \
  -H 'content-type: application/json' -d '{"text": "Which pin is the riskiest?"}'

# The same conversation, with the text as it is written
curl -sN localhost:8000/conversations/$ID/messages/stream -H "authorization: Bearer $TOKEN" \
  -H 'content-type: application/json' -d '{"text": "How do I fix it?"}'
```

`http://localhost:8000/docs` shows every route, reply and error. Several server processes can share the database on one machine. Started this way, uvicorn takes its address and its shutdown limit from the command line, and without that limit it waits for open streams for ever:

```bash
uv run uvicorn --factory dep_doctor.server:app --workers 2 \
  --port 8000 --timeout-graceful-shutdown 10
```

## Testing

```bash
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest            # offline: no key, nothing leaves your machine
```

The offline tests start the service on localhost, with the real Claude Code CLI behind it. [`tests/scripted_api.py`](tests/scripted_api.py) stands in for the Claude API and plays a scripted model. [`tests/integration/test_sdk_facts.py`](tests/integration/test_sdk_facts.py) pins down the SDK behavior this design depends on. What a scripted model can't show is how good a real one's answers are.

The live test sends three messages to the real model. Each stops at $0.25, plus whatever answer is being written at that moment, so it costs at most about $0.75:

```bash
DEP_DOCTOR_TESTS_USE_LIVE_API=true uv run pytest -m live -s
```

CI runs lint, types and the offline tests on Python 3.12, 3.13 and 3.14, plus zizmor and gitleaks. Fake secrets contain `FAKEFAKEFAKE`.

## License

[MIT](LICENSE)
