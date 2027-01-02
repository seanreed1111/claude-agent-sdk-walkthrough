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
10. [Going further](#10-going-further)
11. [What this can't show](#11-what-this-cant-show)
12. [Pinned versions](#12-pinned-versions)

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
| Going further | `further/`, `job_record.py` |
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

- What a hook adds is cut to a preview above 10,000 characters. `_put_back` doesn't shorten its text, so a few hundred decided folders are too many. The limit is per hook. [Going further](#10-going-further) has an answer.
- If `_put_back` raised, the run would go on without its text. Here it only reads memory. With a database behind it, it needs a second try.
- `_said` and `_protected` live as long as the process. A resumed session in a new process needs them from storage. [Going further](#10-going-further) has that too.

## 4. The drive, the system of record

`SharedDrive` (`src/long_runs/drive.py::45`) is the protocol that the agent and its tools use. `InMemoryDrive` (`src/long_runs/drive.py::64`) is the one implementation. Each `delete` and `keep` adds a `Decision` (`src/long_runs/drive.py::35`), so progress is a fact about the drive and not something that the model has to remember.

`drive_server` (`src/long_runs/tools.py::29`) wraps it in an MCP server inside the process. A wrong folder name comes back as a tool error that the model can read. Every other exception goes through to the SDK.

## 5. The lab

`Lab` (`src/long_runs/lab.py::61`) gives one run an empty home, an empty working folder and a scripted API. `seal` (`src/long_runs/lab.py::75`) ties the agent's options to it:

- The CLI is started by a small script with `env -i`, because `ClaudeAgentOptions.env` only adds to what your shell has exported. Your key and your settings can't get in. `play` uses the default `Settings` for the same reason.
- `CLAUDE_CODE_AUTO_COMPACT_WINDOW` is set to 100,000, the smallest value that the CLI accepts. The lab sets it last, so an agent's own options can't move the moment away.
- The run gets the job's number of turns (150 unless the job says otherwise) and no budget. The CLI puts a price on the made-up tokens, and a budget would end a free run for money that nobody spends.

`play` (`src/long_runs/lab.py::198`) runs one job and returns `Played` (`src/long_runs/lab.py::174`): the report, the drive and every request. An exception in the scripted model is raised again here. The CLI alone would end with `success` and an "API Error" text.

`WatchedDrive` (`src/long_runs/lab.py::146`) is where the person's messages come from. It calls the lab after each decision, from inside the tool call. So the message is in the very next request, on every run. Sent from the message loop, it would arrive sometimes earlier and sometimes later.

`ScriptedApi` (`src/long_runs/scripted_api.py::90`) reports input tokens that follow the size of the request, at four characters per token. Claude Code goes by that number. The stand-ins in posts 1 to 7 report a fixed one, so nothing ever fills up there.

## 6. The played model

`PlayedModel` (`src/long_runs/played_model.py::57`) is a frozen dataclass without any memory. `reply` (`src/long_runs/played_model.py::64`) works out the next step from the request alone:

1. Is this a request for a summary? Then write one (`src/long_runs/played_model.py::130`).
2. Is there a folder that was inspected and not decided? Decide (`src/long_runs/played_model.py::106`). After a call that was cut off, it lists the folders again first. It keeps a folder if it can read a rule for its project anywhere in the request.
3. Otherwise inspect the first folder that nothing calls done. `dealt_with` (`src/long_runs/played_model.py::42`) reads that out of free text: a line with a word like decided, deleted, kept or done counts, and so do the lines below it. A line that says what is left doesn't.
4. Nothing left: give the final answer, with the questions that are still in the request.

Two switches change its character. `breaks_rules` ignores every rule. `summary_keeps_rules` is the good day. By default the summary leaves out rules and progress, which breaks what Claude Code asks for. It's the worst case on purpose, and the lesson says so.

## 7. The jobs

All of them are in `jobs.py`.

| Job | What it's for |
|---|---|
| `SHORT` (`src/long_runs/jobs.py::69`) | The demo on which every version looks right. No compaction |
| `MAIN` (`src/long_runs/jobs.py::45`) | One compaction, while folder 9 is inspected and not decided. The Heron and Payroll folders come after it |
| `RENAMED` (`src/long_runs/jobs.py::80`) | `MAIN` with other folder names, so that a guard can't go by names |
| `LONG` (`src/long_runs/jobs.py::94`) | Several compactions and two messages during the run |
| `MOSTLY_KEPT` (`src/long_runs/jobs.py::147`) | 14 large folders that all stay. An agent that loses its place never finishes it |
| `WORDY` (`src/long_runs/jobs.py::116`) | Going further: a pasted mail of about 9,800 characters, then a rule that nobody ticks |
| `MANY` (`src/long_runs/jobs.py::129`) | Going further: 125 small folders with long names and 8 large ones, which all stay |

The sizes are chosen with care. A tool result above about 50,000 characters is replaced by a preview, and would fill nothing. And if all folders of `MAIN` were large, versions 0 to 3 would never end, and the right fix in step 2 would look worse than the bug.

## 8. The checks

`tests/steps/test_step_N_*.py` holds the checks of each step. They go by the drive, the final answer and the requests, never by the names in your code. Each failure is one sentence without a traceback (`tests/steps/expect.py`).

`tests/conftest.py` adds the option `--cleaner FILE`. `lesson check` passes your file. A plain `pytest` plays the finished answer, which is what CI does.

`tests/test_the_checks_have_teeth.py` plays the checks on all seven answers, each in a pytest of its own. An answer has to pass its own step and fail the next one, for that step's reason. So a check that always passes would be found.

`tests/test_sdk_facts.py` tests the SDK and the CLI, not this project. Run it first after raising the pin.

## 9. The `lesson` command

`main` (`src/long_runs/cli.py::205`) has six commands. `start` copies `step_0.py` and never overwrites. `run` plays one job with your file or an answer. `check` starts pytest as a subprocess (`src/long_runs/cli.py::147`). `answer` is a diff of two answers (`src/long_runs/cli.py::164`). `steps` plays `MAIN` with every answer, and again with a model that breaks the rules (`src/long_runs/cli.py::83`). `further` plays the two topics of [going further](#10-going-further).

It works from this folder only, because your copy and the checks aren't part of the package.

## 10. Going further

The `SessionStart` hook isn't an official part of the Python SDK. If an upgrade stops calling it, `tests/test_sdk_facts.py` fails, and `more_than_a_hook_can_add.py` stops deleting after the first summary.

Three more agents live in `src/long_runs/further/`. The steps don't need them, and the blog post explains them.

```mermaid
flowchart LR
    P([person]) -- "tell(), protect()" --> R[("SqliteJobRecord:<br/>words, ticks, session id")]
    R --> G{"guard"}
    R --> H{{"hooks after a compaction"}}
    R --> N["first message after a restart"]
    D[("drive")] --> H
    D --> N
    D -- "only what is undecided" --> L["list_folders"]
```

- `resume_only.py` is step 6 with the SDK's `resume`, and wrong on purpose (`src/long_runs/further/resume_only.py::18`). `_said` and `_protected` are empty in the new process.
- `pick_up_from_a_record.py` keeps both in a `JobRecord` (`src/long_runs/job_record.py::16`), a protocol with one implementation, `SqliteJobRecord` (`src/long_runs/job_record.py::35`). `run` (`src/long_runs/further/pick_up_from_a_record.py::105`) starts a job or goes on with it, whichever the record calls for. `_what_is_known` (`src/long_runs/further/pick_up_from_a_record.py::88`) is the one text that both moments need: after a compaction it goes through the hook, after a restart into the prompt, because our `SessionStart` hook doesn't run on a resume.
- `more_than_a_hook_can_add.py` also deals with size. `words` (`src/long_runs/further/more_than_a_hook_can_add.py::72`) shortens long messages and raises when that isn't enough. `_knows_the_words` is switched off before a summary (`src/long_runs/further/more_than_a_hook_can_add.py::140`) and on again once the words are back (`src/long_runs/further/more_than_a_hook_can_add.py::151`). In between, the guard refuses every delete and the report lists them in `kept_in_doubt` (`src/long_runs/further/more_than_a_hook_can_add.py::119`).

If the old session can't be found, both start a new one with the same text. That happens on another machine, and also after a crash in the first moments of a run, because Claude Code writes its file slightly later than it works. For the same reason, the last steps can be missing from a session that is there. `pick_up_from_a_record.py` names every decided folder in its first message, so that does no harm. `more_than_a_hook_can_add.py` names none, so its first message tells the model to call `list_folders` before anything else. Without that, the model would go by an old list.

`play(..., dies_after=5)` kills the CLI with `SIGKILL` from inside the fifth decision (`src/long_runs/lab.py::109`), after the drive has made it and before the call answers. Then it throws the agent away and makes a new one. The Python process itself goes on, so this shows what a fresh object knows, not what a crash does to SQLite. `loses_lines` also cuts the end off the saved conversation (`src/long_runs/lab.py::125`), which a real crash does only now and then.

`SqliteJobRecord` opens the file for each call and blocks the event loop while it writes. For a few short rows that's fine. It has no lock against two processes that pick up the same job.

## 11. What this can't show

- **How often a real model loses a rule.** The summary is scripted. No run with a real model has been made.
- **That a model follows what it's told.** The checks for steps 2 to 4 show that the words are in the request. Only the guard is independent of the model.
- **Other versions.** After an upgrade, run `tests/test_sdk_facts.py`.
- **Windows without WSL.** The sealed CLI is a shell script.

## 12. Pinned versions

claude-agent-sdk 0.2.205 (bundled Claude Code CLI 2.1.358), anyio 4.17.0, pydantic 2.14.4, pydantic-settings 2.17.0; dev: pytest 9.2.0, ruff 0.17.8, mypy 2.5.0; uv 0.14.0. The exact set is in `pyproject.toml` and `uv.lock`.
