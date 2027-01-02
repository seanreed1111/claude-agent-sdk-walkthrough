# long-runs architecture: an agent that keeps its rules, and the lab that tests it

How the finished agent survives a compaction, how the lab makes one happen for free, and how the checks judge your code. Written for claude-agent-sdk 0.2.205 (Claude Code CLI 2.1.358). Code references use `path::line`.

## Contents

1. [The big picture](#1-the-big-picture)
2. [The agent](#2-the-agent)
3. [What happens at a compaction](#3-what-happens-at-a-compaction)
4. [The drive, the system of record](#4-the-drive-the-system-of-record)
5. [The lab](#5-the-lab)
6. [The played model](#6-the-played-model)
7. [The jobs](#7-the-jobs)
8. [The checks](#8-the-checks)
9. [The `lesson` command](#9-the-lesson-command)
10. [What this can't show](#10-what-this-cant-show)
11. [Pinned versions](#11-pinned-versions)

## 1. The big picture

Everything is real except the model. The SDK starts the Claude Code CLI that ships with it. The CLI runs the agent loop, calls the tools and hooks, and decides when to sum up the conversation. Only the replies of the Claude API are scripted.

```mermaid
flowchart TB
    subgraph py [your Python process]
      CLEANER["Cleaner: options, hooks, run, tell"] --> SDK[ClaudeSDKClient]
      TOOLS["four tools in an in-process MCP server"] --> DRIVE[("WatchedDrive")]
      CLEANER -- "decisions, folder()" --> DRIVE
      API["ScriptedApi on 127.0.0.1"] --> MODEL[PlayedModel]
    end
    subgraph cc [Claude Code CLI, sealed environment]
      LOOP[agent loop and compaction]
    end
    SDK <--> LOOP
    LOOP -- "tool calls" --> TOOLS
    LOOP -- "hooks" --> CLEANER
    LOOP <-- "POST /v1/messages" --> API
```

| Part | File |
|---|---|
| The agent after each step | `src/long_runs/answers/step_0.py` to `step_6.py` |
| What no step changes | `base_options.py`, `tools.py`, `drive.py`, `report.py`, `config.py` |
| The lab | `lab.py`, `scripted_api.py`, `played_model.py`, `what_was_sent.py`, `jobs.py` |
| The command line | `cli.py`, `load.py` |

## 2. The agent

`Cleaner` in `step_6.py` (`src/long_runs/answers/step_6.py::43`) is the finished version. It owns three things that the conversation can't be trusted with: what was said (`_said`), what is protected (`_protected`) and a way to reach the drive.

- `options` (`src/long_runs/answers/step_6.py::51`) starts from `base_options` (`src/long_runs/base_options.py::12`) and adds the system prompt and three hooks.
- `run` (`src/long_runs/answers/step_6.py::97`) reads the messages up to the result and collects compactions on the way.
- `tell` (`src/long_runs/answers/step_6.py::114`) stores the text before it sends it.
- `protect` (`src/long_runs/answers/step_6.py::120`) is the structured twin of `tell`: a tick box in an app, not a sentence. The guard only goes by this.

`base_options` sets `tools=[]` and `setting_sources=[]`, so the agent has its four tools and nothing else, and loads no settings and no CLAUDE.md.

## 3. What happens at a compaction

```mermaid
sequenceDiagram
    participant C as Claude Code CLI
    participant H as Cleaner's hooks
    participant M as model
    participant D as drive
    C->>C: the conversation is nearly full
    C->>H: PreCompact
    H-->>C: systemMessage: keep the questions
    C->>M: the whole conversation + "sum it up" + Additional Instructions
    M-->>C: the summary
    C->>H: SessionStart, source "compact"
    H->>D: decisions
    H-->>C: additionalContext: what was said, what is decided
    C->>M: system prompt, summary, last tool call and result, additionalContext
    C-->>H: SystemMessage "compact_boundary" (in run)
```

- `_steer_summary` (`src/long_runs/answers/step_6.py::78`) answers `PreCompact`. In 0.2.205 the text has to go in `systemMessage`. `hookSpecificOutput` is refused for this event.
- `_put_back` (`src/long_runs/answers/step_6.py::83`) answers `SessionStart` with the matcher `compact`. The SDK's `HookEvent` type doesn't list that event in 0.2.205, hence the cast (`src/long_runs/answers/step_6.py::34`).
- `_guard` (`src/long_runs/answers/step_6.py::64`) has nothing to do with compaction. It runs before every delete, with `on_failure="block"`, so a drive that doesn't answer means no delete.

Limits of this design:

- What a hook adds is cut to a preview above 10,000 characters. `_put_back` doesn't shorten its text, so a few hundred decided folders are too many. Then let `list_folders` leave out what is decided.
- If `_put_back` raised, the run would go on without its text. Here it only reads memory. With a database behind it, it needs a second try.
- `_said` and `_protected` live as long as the process. A resumed session in a new process would need them from storage.

## 4. The drive, the system of record

`SharedDrive` (`src/long_runs/drive.py::45`) is the protocol that the agent and its tools use. `InMemoryDrive` (`src/long_runs/drive.py::64`) is the one implementation. Each `delete` and `keep` adds a `Decision` (`src/long_runs/drive.py::35`), so progress is a fact about the drive and not something that the model has to remember.

`drive_server` (`src/long_runs/tools.py::29`) wraps it in an MCP server inside the process. A wrong folder name comes back as a tool error that the model can read. Every other exception goes through to the SDK.

## 5. The lab

`Lab` (`src/long_runs/lab.py::58`) gives one run an empty home, an empty working folder and a scripted API. `seal` (`src/long_runs/lab.py::70`) ties the agent's options to it:

- The CLI is started by a small script with `env -i`, because `ClaudeAgentOptions.env` only adds to what your shell has exported. Your key and your settings can't get in. `play` uses the default `Settings` for the same reason.
- `CLAUDE_CODE_AUTO_COMPACT_WINDOW` is set to 100,000, the smallest value that the CLI accepts. The lab sets it last, so an agent's own options can't move the moment away.
- The run gets 150 turns and no budget. The CLI puts a price on the made-up tokens, and a budget would end a free run for money that nobody spends.

`play` (`src/long_runs/lab.py::167`) runs one job and returns `Played` (`src/long_runs/lab.py::143`): the report, the drive and every request. An exception in the scripted model is raised again here. The CLI alone would end with `success` and an "API Error" text.

`WatchedDrive` (`src/long_runs/lab.py::115`) is where the person's messages come from. It calls the lab after each decision, from inside the tool call. So the message is in the very next request, on every run. Sent from the message loop, it would arrive sometimes earlier and sometimes later.

`ScriptedApi` (`src/long_runs/scripted_api.py::90`) reports input tokens that follow the size of the request, at four characters per token. Claude Code goes by that number. The stand-ins in posts 1 to 7 report a fixed one, so nothing ever fills up there.

## 6. The played model

`PlayedModel` (`src/long_runs/played_model.py::54`) is a frozen dataclass without any memory. `reply` (`src/long_runs/played_model.py::61`) works out the next step from the request alone:

1. Is this a request for a summary? Then write one (`src/long_runs/played_model.py::110`).
2. Is there a folder that was inspected and not decided? Decide (`src/long_runs/played_model.py::92`). It keeps a folder if it can read a rule for its project anywhere in the request.
3. Otherwise inspect the first folder that nothing calls done. `dealt_with` (`src/long_runs/played_model.py::39`) reads that out of free text: a line with a word like decided, deleted, kept or done counts, and so do the lines below it. A line that says what is left doesn't.
4. Nothing left: give the final answer, with the questions that are still in the request.

Two switches change its character. `breaks_rules` ignores every rule. `summary_keeps_rules` is the good day. By default the summary leaves out rules and progress, which breaks what Claude Code asks for. It's the worst case on purpose, and the lesson says so.

## 7. The jobs

All of them are in `jobs.py`.

| Job | What it's for |
|---|---|
| `SHORT` (`src/long_runs/jobs.py::68`) | The demo on which every version looks right. No compaction |
| `MAIN` (`src/long_runs/jobs.py::44`) | One compaction, while folder 9 is inspected and not decided. The Heron and Payroll folders come after it |
| `RENAMED` (`src/long_runs/jobs.py::79`) | `MAIN` with other folder names, so that a guard can't go by names |
| `LONG` (`src/long_runs/jobs.py::93`) | Several compactions and two messages during the run |
| `MOSTLY_KEPT` (`src/long_runs/jobs.py::111`) | 14 large folders that all stay. An agent that loses its place never finishes it |

The sizes are chosen with care. A tool result above about 50,000 characters is replaced by a preview, and would fill nothing. And if all folders of `MAIN` were large, versions 0 to 3 would never end, and the right fix in step 2 would look worse than the bug.

## 8. The checks

`tests/steps/test_step_N_*.py` holds the checks of each step. They go by the drive, the final answer and the requests, never by the names in your code. Each failure is one sentence without a traceback (`tests/steps/expect.py`).

`tests/conftest.py` adds the option `--cleaner FILE`. `lesson check` passes your file. A plain `pytest` plays the finished answer, which is what CI does.

`tests/test_the_checks_have_teeth.py` plays the checks on all seven answers, each in a pytest of its own. An answer has to pass its own step and fail the next one, for that step's reason. So a check that always passes would be found.

`tests/test_sdk_facts.py` tests the SDK and the CLI, not this project. Run it first after raising the pin.

## 9. The `lesson` command

`main` (`src/long_runs/cli.py::149`) has five commands. `start` copies `step_0.py` and never overwrites. `run` plays one job with your file or an answer. `check` starts pytest as a subprocess (`src/long_runs/cli.py::93`). `answer` is a diff of two answers (`src/long_runs/cli.py::110`). `steps` plays `MAIN` with every answer, and again with a model that breaks the rules (`src/long_runs/cli.py::73`).

It works from this folder only, because your copy and the checks aren't part of the package.

## 10. What this can't show

- **How often a real model loses a rule.** The summary is scripted. No run with a real model has been made.
- **That a model follows what it's told.** The checks for steps 2 to 4 show that the words are in the request. Only the guard is independent of the model.
- **Other versions.** After an upgrade, run `tests/test_sdk_facts.py`.
- **Windows without WSL.** The sealed CLI is a shell script.

## 11. Pinned versions

claude-agent-sdk 0.2.205 (bundled Claude Code CLI 2.1.358), anyio 4.17.0, pydantic 2.14.4, pydantic-settings 2.17.0; dev: pytest 9.2.0, ruff 0.17.8, mypy 2.5.0; uv 0.14.0. The exact set is in `pyproject.toml` and `uv.lock`.
