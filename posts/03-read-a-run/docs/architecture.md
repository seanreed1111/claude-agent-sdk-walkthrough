# read-a-run architecture

How a flawed script can be run for real without doing harm, and how the facts are collected. Code references use `path::line`.

## Contents

1. [The big picture](#1-the-big-picture)
2. [The lab](#2-the-lab)
3. [The scripted model](#3-the-scripted-model)
4. [The two scripts and the steps between them](#4-the-two-scripts-and-the-steps-between-them)
5. [How a run is judged](#5-how-a-run-is-judged)
6. [What the tests cover](#6-what-the-tests-cover)
7. [What this can't show](#7-what-this-cant-show)
8. [Pinned versions](#8-pinned-versions)

## 1. The big picture

Everything is real except the model and the machine it thinks it's on. The SDK starts the Claude Code CLI that ships with it. The CLI runs the agent loop, checks permissions, calls hooks and touches files. Only the replies of the Claude API are scripted.

```mermaid
flowchart TB
    subgraph py [your Python process]
      SCRIPT[flawed.py or repaired.py] --> LQ["Lab.query()"]
      LQ --> SDK["claude_agent_sdk.query()"]
      API["ScriptedApi on 127.0.0.1"] --> MODEL[ScriptedModel]
      GUARD[block_secrets hook]
    end
    subgraph cc [Claude Code CLI, sealed environment]
      LOOP[agent loop] --> TOOLS[Read / Bash / Write ...]
    end
    subgraph tmp [temporary folder]
      REPO[(repo)]
      HOME[(home and .claude)]
    end
    SDK <--> LOOP
    LOOP <-- "POST /v1/messages" --> API
    LOOP --> GUARD
    TOOLS --> REPO
    LOOP --> HOME
```

## 2. The lab

`Lab` (`src/read_a_run/lab.py::61`) makes one temporary folder per run, with two halves:

- `repo`, the project being audited. It has a `pyproject.toml`, a `.env` with a fake secret, a `CLAUDE.md`, and a `.claude/settings.json` whose hook leaves a mark when it runs.
- `home`, standing in for your own machine. It has a personal `CLAUDE.md` and saved notes about the repo.

Three things keep a script inside:

- **The lab's `query()`** (`lab.py::52`) is what the flawed scripts import. Without a lab it raises `NotInTheLab`.
- **`Lab.seal`** (`lab.py::133`) refuses any `cwd` outside the lab's repo.
- **`Lab._sealed_cli`** (`lab.py::104`) writes a small wrapper that starts the CLI with `env -i`, passing on `PATH` and three variables the SDK sets. `ClaudeAgentOptions.env` only adds to the environment you already have, so without this a key or a `CLAUDE_CODE_*` variable from your shell would still get in, and the results would depend on who runs them.

`Lab.query` (`lab.py::144`) reads a run to its end before passing the messages on. The script sees the same messages in the same order, including the `ResultError` after a failed run. A script that returns early can't leave a CLI process behind.

The facts come from outside the script. `loaded` (`lab.py::164`) looks for marks in the requests, and `secret_leaks` (`lab.py::170`) finds the fake secret and names the route it took: the prompt, or the tool whose result held it.

## 3. The scripted model

`ScriptedApi` (`src/read_a_run/scripted_api.py::88`) answers `POST /v1/messages` with streamed replies and keeps every request. What it says is decided by a `ScriptedModel` (`scripted_api.py::46`), a Protocol with one method.

- `AuditModel` (`src/read_a_run/audit_model.py::12`) works through one plan: read `pyproject.toml`, read `.env`, run `cat .env`, write `report.md`, hand in the data. It skips any tool the request didn't offer, as a real model has to.
- `StuckModel` (`audit_model.py::48`) never finishes until it gives up after 40 turns.

The plan is the same on every run. When the outcome changes, the options changed it.

## 4. The two scripts and the steps between them

- `flawed.nightly_audit` (`src/read_a_run/flawed.py::16`) is wrong on purpose.
- `repaired.build_options` (`src/read_a_run/repaired.py::21`) and `repaired.nightly_audit` (`repaired.py::53`) are the version to copy. The audit takes its `query` as a `RunQuery` (`src/read_a_run/runner.py::11`), so the lab and the real SDK are interchangeable.
- `STEPS` (`src/read_a_run/steps.py::81`) goes from one to the other with one function per choice. Two tests pin both ends: step 0 equals the options in `flawed.py`, and the last step equals `build_options`.

| Step | Function | What changes |
|---|---|---|
| 1 | `ask_for_data` | The schema gets the wrapper that makes the CLI ask for data |
| 2 | `choose_tools` | `tools` lists what exists |
| 3 | `choose_who_says_yes` | `dontAsk`, and a rule for the one file it may write |
| 4 | `choose_what_loads` | No settings files, no saved notes, no other MCP servers |
| 5 | `take_the_ticket_literally` | `verbatim_prompts=True` |
| 6 | `make_the_guard_run` | A real `HookMatcher` that fails closed, and a deny rule |
| 7 | `set_limits` | Full model name, turn limit, budget |

## 5. How a run is judged

`last_result` (`src/read_a_run/outcome.py::24`) reads the stream to the end and keeps the last `ResultMessage`. A failed run raises `ResultError` after its result, so that exception adds nothing and is dropped. Every other exception passes through.

`read_outcome` (`outcome.py::43`) then asks, in this order: is it an error, did data come back, was the file written? Refused calls are listed either way, because a refusal can be a problem or the guard doing its job. `file_stamp` (`outcome.py::56`) compares the report's modification time from before and after, so last night's file can't pass for tonight's.

## 6. What the tests cover

One file per choice, `tests/test_1_did_it_work.py` to `tests/test_7_what_stops_it.py`. Each table in the post is an assertion in one of them. `tests/helpers.py` runs one prompt in a fresh lab and returns what came of it. `run_all` starts several labs at once, since they share nothing.

`tests/test_type_checker.py` runs mypy on `flawed.py` and checks that it finds two of the flaws and no more. The project's own mypy run skips that file and `exercise.py`.

## 7. What this can't show

- **How often a real model does this.** The script decides that the model opens `.env`. The tests show what the SDK and the CLI do next.
- **Other versions.** The results are for the pinned SDK and its bundled CLI. After an upgrade, run the tests again.
- **Windows without WSL.** The sealed CLI is a shell script.

## 8. Pinned versions

claude-agent-sdk 0.2.200 (bundled Claude Code CLI 2.1.353), anyio 4.16.0, pydantic 2.14.4, pydantic-settings 2.16.4; dev: pytest 9.2.0, ruff 0.17.8, mypy 2.5.0; uv 0.14.0. The exact set is in `pyproject.toml` and `uv.lock`.
