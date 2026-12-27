# dep-doctor as a service: architecture

How one message travels through the service, who may do what, and what happens when something goes wrong. Code references use `path::line`.

## Contents

1. [The big picture](#1-the-big-picture)
2. [One message, start to finish](#2-one-message-start-to-finish)
3. [Whose conversation is it?](#3-whose-conversation-is-it)
4. [The claim](#4-the-claim)
5. [Transcripts](#5-transcripts)
6. [How a run ends](#6-how-a-run-ends)
7. [What the agent can reach](#7-what-the-agent-can-reach)
8. [Every limit, and what it ends](#8-every-limit-and-what-it-ends)
9. [What this does not protect against](#9-what-this-does-not-protect-against)
10. [Testing seams](#10-testing-seams)
11. [Pinned versions](#11-pinned-versions)

## 1. The big picture

```mermaid
flowchart TB
    subgraph py [Python process: uvicorn and FastAPI]
      API[api.py: login, routes, status codes] --> TURNS[turns.py: one task per message]
      TURNS --> REG[register.py: owner, claim, ledger]
      TURNS --> STORE[transcripts.py: SessionStore]
      TOOLS[tools.py: two look-ups, in process]
      GUARD[permissions.py: PreToolUse hook]
    end
    REG & STORE --> DB[(one SQLite file)]
    TURNS -- "ClaudeSDKClient" --> CLI[Claude Code CLI, one process per message]
    CLI --> GUARD & TOOLS
    CLI --> CLAUDE[(Claude API)]
    TOOLS --> WEB[(pypi.org, api.osv.dev)]
```

Nothing about a conversation stays in memory between messages. That is the choice the rest follows from: any process can answer the next message, and a restart loses nothing that was saved.

- `create_app()` (`src/dep_doctor/api.py::92`) wires the parts together. `Parts` (`src/dep_doctor/api.py::60`) lists everything that can be swapped, and `default_parts()` (`src/dep_doctor/api.py::72`) fills it.
- `server.py` is the only place that builds `Settings` (`src/dep_doctor/server.py::27`). It refuses to start without an API key of its own or without any login token (`src/dep_doctor/server.py::13`).
- `starting_point.py` is the first version from the post. It is wrong on purpose and never mounted in the service.

## 2. One message, start to finish

1. `answering()` (`src/dep_doctor/api.py::125`) is a FastAPI dependency with `yield`. Login, conversation id and question are its own parameters. If the question were a parameter of the endpoint, FastAPI would start this dependency, and a paid run, before rejecting an invalid body.
2. `Turns.open()` (`src/dep_doctor/turns.py::138`) finds the conversation and its project and claims the turn. A `Refused` leaves here, before any task starts, and becomes a status code in `_refuse()` (`src/dep_doctor/api.py::85`).
3. It starts one task, `_work()` (`src/dep_doctor/turns.py::162`), and hands the caller the reading end of a stream of events. The stream has no size limit, so a slow reader can't slow the agent down.
4. `_converse()` (`src/dep_doctor/turns.py::174`) builds the options, connects a `ClaudeSDKClient`, sends the question and passes on what `events_of()` (`src/dep_doctor/turns.py::102`) lets a client see. Tool inputs stay on the server, because they contain its paths.
5. When the client has closed, `_close()` (`src/dep_doctor/turns.py::204`) settles the turn and only then sends the last event. So the next message is never refused as too early.
6. The endpoints only read events: `ask()` (`src/dep_doctor/api.py::145`) waits for the last one, `ask_and_watch()` (`src/dep_doctor/api.py::159`) passes all of them on.

## 3. Whose conversation is it?

The user comes from the login (`src/dep_doctor/api.py::115`), never from a body or a URL. Request models refuse unknown fields (`src/dep_doctor/models.py::20`), so `{"text": "...", "user": "bob"}` is a 422.

Three checks stand between one user and another's conversation:

| Check | Where | Without it |
|---|---|---|
| The conversation has this owner | `_find()` (`src/dep_doctor/register.py::39`) | anybody with the id could read on |
| The store only sees this owner's rows | `SqliteSessionStore` (`src/dep_doctor/transcripts.py::16`) | a bug in the first check would be enough |
| The run's config folder is new and empty | `build_options()` (`src/dep_doctor/options.py::64`) | the SDK falls back to transcripts on disk when the store has none |

Somebody else's conversation and one that doesn't exist get the same 404.

`find_project()` (`src/dep_doctor/projects.py::10`) turns a project name into a folder. Names can't contain dots or slashes (`src/dep_doctor/models.py::12`), and links don't count. It runs for every message, because the folder may have changed since the last one.

`DemoLogin` (`src/dep_doctor/login.py::20`) is a stand-in behind the `Login` Protocol.

## 4. The claim

`SqliteRegister.claim()` (`src/dep_doctor/register.py::72`) checks everything and inserts the turn in one `BEGIN IMMEDIATE` transaction (`src/dep_doctor/database.py::64`). Two claims can't both see a free conversation, whether they come from one process or several.

| Order | Question | Refusal | Status |
|---|---|---|---|
| 1 | Is it this user's conversation? | `not_found` | 404 |
| 2 | Is it still answering? | `busy` | 409 |
| 3 | How many messages has this user in progress? | `user_busy` | 429 |
| 4 | Would this message fit the user's 24 hours? | `daily_limit` | 429 |
| 5 | How many are in progress for everybody? | `server_full` | 503 |

The row reserves the full budget of one message. `settle()` (`src/dep_doctor/register.py::115`) replaces it with the real cost, or leaves it when nobody knows the cost. If the server dies, nobody settles: the reservation stays charged and the conversation is free again when the lease runs out, which is the time limit plus 90 seconds (`src/dep_doctor/register.py::17`).

## 5. Transcripts

The conversation id is also the SDK's session id, chosen by us before the first run. `SqliteTranscripts.has()` (`src/dep_doctor/transcripts.py::77`) decides between `session_id=` for a first message and `resume=` for a follow-up.

`append()` (`src/dep_doctor/transcripts.py::30`) stores entries as they come, drops repeats by `uuid`, and leaves out one kind of entry (see [section 6](#6-how-a-run-ends)). `load()` (`src/dep_doctor/transcripts.py::47`) returns them in order. Both pass the SDK's own conformance checks. The CLI's copy on disk goes away with the run's config folder.

With the SDK's default `session_store_flush="batched"`, a turn is saved when it ends. A `kill -9` in the middle leaves nothing of it, unless the turn had already grown past 500 entries or 1 MiB, when the SDK saves early. If saving fails, the SDK sends a `MirrorErrorMessage` and carries on; the answer then has `is_saved: false` (`src/dep_doctor/turns.py::79`).

The key includes the project's folder. Move `workspaces_dir`, and every message to an old conversation ends as `crashed`, because the SDK no longer finds the transcript.

## 6. How a run ends

`Turn.final()` (`src/dep_doctor/turns.py::85`) is the one place that decides what a run came to.

| What happened | `reason` | Cost on the ledger |
|---|---|---|
| It answered | (`answered`) | reported |
| The reader of a stream left, or the server is stopping | `stopped` | reported after the interrupt |
| Time ran out | `timed_out` | reported after the interrupt, or 0 if it never got to ask |
| Turns or money ran out | `turn_limit`, `budget` | reported |
| The Claude API refused | `api_error` | reported |
| A bug | `crashed` | reported if known, otherwise the reservation |

`_stop()` (`src/dep_doctor/turns.py::225`) interrupts and reads at the same time. The reply to an interrupt waits behind the messages already in the SDK's buffer, so `interrupt()` alone hangs when that buffer is full.

A run that is stopped is stopped by the task that owns it, under a shield (`src/dep_doctor/turns.py::228`). FastAPI leaves the dependency when the response is over or its reader is gone, and that cancels the task. Code in the endpoint's own `finally` would not do: a generator that waits for a slow reader only hears about the end when Python cleans it up, some time later.

On SIGTERM, uvicorn waits up to `timeout_graceful_shutdown` (`src/dep_doctor/server.py::34`), then cancels open requests and doesn't wait for them to clean up. The lifespan's shutdown does (`src/dep_doctor/api.py::108`).

The cost comes from `ResultMessage.total_cost_usd`. A resumed run adds its own cost to the total it finds in the transcript, in an entry of type `cost-state`. The CLI writes that entry when it exits, so whether it reaches a store depends on how the run ended. Our store never keeps it (`src/dep_doctor/transcripts.py::37`), so the reported cost always covers this message alone.

## 7. What the agent can reach

One `PreToolUse` hook decides on every tool call (`src/dep_doctor/permissions.py::56`): `Read` and `Glob` inside this user's project, the two look-ups, nothing else. If the hook crashes, the call is blocked.

- Links are followed before the check, so a link to another user's folder is outside, and a link to `.env` is a secret (`src/dep_doctor/permissions.py::24`).
- `~` and spaces around a path are refused, because for `Glob` Claude Code expands and trims them after the hook has seen the raw text.
- `verbatim_prompts=True` (`src/dep_doctor/options.py::50`): without it, `@/path/to/file` in a user's message is replaced by that file, past every hook, and `/clear` is a command.
- `setting_sources=[]` and `strict_mcp_config=True` (`src/dep_doctor/options.py::56`): a project's own `CLAUDE.md`, `.claude/settings.json` and `.mcp.json` are ignored. They could start programs on the server.
- The system prompt isn't snapshotted (`src/dep_doctor/options.py::36`), so a fix to the instructions reaches conversations that started before it.

A file in the project can still talk the agent into a wrong answer. It can only do so in its owner's conversation and with its owner's budget.

## 8. Every limit, and what it ends

| Limit | Where | Counts | At the limit |
|---|---|---|---|
| `max_turns`, `max_budget_usd` | `build_options()` (`src/dep_doctor/options.py::39`) | this message only, even in a resumed conversation | `turn_limit`, `budget` |
| `turn_timeout_seconds` | `_converse()` (`src/dep_doctor/turns.py::180`) | connecting and answering | `timed_out` |
| one message at a time | `claim()` | active turns of the conversation | `busy` |
| `max_parallel_per_user`, `max_parallel` | `claim()` | active turns, over all server processes | `user_busy`, `server_full` |
| `daily_budget_usd` | `claim()` | costs and open reservations in the last 24 hours | `daily_limit` |
| length of a message | `Question` (`src/dep_doctor/models.py::38`) | characters | 422 |

## 9. What this does not protect against

- **A stolen token.** The login is a stand-in. There is no expiry, no revocation and no TLS.
- **A hole in Claude Code or in the path check.** All agents run as one system user. For users you don't trust, give each run a sandbox of its own. A path check can't see hard links.
- **Other machines.** SQLite is for one machine. `Register`, `Transcripts` and the SDK's `SessionStore` are the Protocols to implement for a database server.
- **A repeated request.** A client that times out and sends its message again asks twice and pays twice.
- **Growing histories.** A conversation is sent to the model again with every message, so later messages cost more.
- **Overshoot.** The CLI checks its budget between replies. The last one can go over.
- **Old data.** Nothing is ever deleted. After a `kill -9`, a run's temporary folders (`dep-doctor-*`, `claude-resume-*`) stay in the system's temp folder, with the transcript in them.
- **Clients of the plain route who leave.** The run goes on to its end, and is paid for.

## 10. Testing seams

- `Login` (`src/dep_doctor/login.py::14`), `Register` (`src/dep_doctor/register.py::21`), `Transcripts` (`src/dep_doctor/transcripts.py::59`), `PackageIndex` (`src/dep_doctor/pypi.py::20`), `VulnerabilityDB` (`src/dep_doctor/osv.py::25`), `Agent` (`src/dep_doctor/turns.py::52`) and `ApiKeyProvider` (`src/dep_doctor/keys.py::16`) are Protocols.
- `tests/integration/conftest.py` starts the service behind a real uvicorn. The only change is the environment of the CLI, which points at `tests/scripted_api.py`.
- `test_sigterm_settles_open_turns` runs the server in a process of its own, because the signal ends that process.
- `tests/integration/test_sdk_facts.py` tests the SDK, not this code. Run it first after raising a pin.

## 11. Pinned versions

claude-agent-sdk 0.2.200 (Claude Code CLI 2.1.353), fastapi 0.168.5, uvicorn 0.58.0, pydantic 2.14.4, pydantic-settings 2.16.4, httpx2 2.18.1, anyio 4.16.0, uv 0.14.0, pytest 9.2.0, ruff 0.17.8, mypy 2.5.0. The offline tests also pass with claude-agent-sdk 0.2.205 (CLI 2.1.358).
