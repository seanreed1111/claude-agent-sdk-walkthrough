# dep-doctor architecture: guards, records and replay

How the fixing agent is kept honest, how each run is written down, and how a run is played again without a model. Code references use `path::line`.

## Contents

1. [The big picture](#1-the-big-picture)
2. [The brief](#2-the-brief)
3. [The workspace](#3-the-workspace)
4. [The job and its open items](#4-the-job-and-its-open-items)
5. [The guards](#5-the-guards)
6. [The tools](#6-the-tools)
7. [The reviewer](#7-the-reviewer)
8. [The end of a run](#8-the-end-of-a-run)
9. [Recording a run](#9-recording-a-run)
10. [A record on disk](#10-a-record-on-disk)
11. [Finding failures](#11-finding-failures)
12. [Playing a run again](#12-playing-a-run-again)
13. [Checkpoints, and what a kill leaves behind](#13-checkpoints-and-what-a-kill-leaves-behind)
14. [Which failure is answered where](#14-which-failure-is-answered-where)
15. [What this does not protect against](#15-what-this-does-not-protect-against)
16. [Testing](#16-testing)
17. [Pinned versions](#17-pinned-versions)

## 1. The big picture

One agent edits, one subagent reviews, and neither of them decides whether the work is done. The program does, from its own record.

```mermaid
flowchart TB
    CLI["run_fix"] --> BRIEF["Brief"]
    CLI --> WS["Workspace: a copy"]
    BRIEF & WS --> JOB[("Job")]
    AGENT["agent"] -- "every tool call, report and stop" --> GUARDS["Guards: hooks"]
    REV["reviewer subagent"] -- "every tool call" --> GUARDS
    GUARDS -- "asks" --> JOB
    AGENT -- "run_tests, ask_owner" --> TOOLS["in-process tools"]
    REV -- "file_verdict" --> TOOLS
    TOOLS -- "record results" --> JOB
    JOB -- "no open items" --> OUT["deliver to the project"]
```

- `run_fix` (`src/dep_doctor/fix.py::100`) builds everything, runs the agent once and makes the final decision.
- `build_options` (`src/dep_doctor/agent.py::70`) is the one place with `ClaudeAgentOptions`.
- The runner closes the run at the first result (`src/dep_doctor/runner.py::21`), because a subagent could otherwise keep spending after the budget is gone.

## 2. The brief

`Brief` (`src/dep_doctor/contracts.py::32`) is the request as data: the pins to move, and whether the code may be edited. `may_edit_code` has three values. `None` means that nobody has decided, and no code treats it as a yes.

`brief_problem` (`src/dep_doctor/brief.py::19`) refuses a request that could never be met before the model is called. `change_problem` (`src/dep_doctor/brief.py::52`) judges a changed file against the file as the job started, so going back is never a problem. For `pyproject.toml` it rebuilds the file from the allowed changes alone and compares the text (`src/dep_doctor/brief.py::73`).

## 3. The workspace

The agent works on a copy (`src/dep_doctor/workspace.py::56`). Links and files named like `.env` are never copied (`src/dep_doctor/workspace.py::18`), so there is no secret to read. The program says which files it left out.

`state()` (`src/dep_doctor/workspace.py::83`) is a fingerprint of all files. It is the key for everything the program knows about them. `deliver()` (`src/dep_doctor/workspace.py::102`) writes the changed files back, unless the project changed in the meantime.

## 4. The job and its open items

`Job` (`src/dep_doctor/job.py::29`) holds the brief, the workspace, the test results and the reviews. Results and reviews are stored per version of the files, so an edit makes them out of date without any extra code.

`open_items()` (`src/dep_doctor/job.py::52`) is the only definition of done. The guards, the report check and the final decision all use it. Its texts are the program's own words, because the Stop hook sends them to the model as an instruction.

`report_problem` (`src/dep_doctor/job.py::83`) compares a report with the record. "Finished" needs an empty list. "Blocked" needs a reason that the record shows, except for `cannot_do_it`.

## 5. The guards

`Guards` (`src/dep_doctor/guards.py::50`) is a set of hooks that share one job. All refusals before a call go through one `PreToolUse` hook (`src/dep_doctor/guards.py::78`), because hooks on the same event run side by side and couldn't rely on each other. It is registered with `on_failure="block"` (`src/dep_doctor/guards.py::290`), so a bug in a guard refuses the call.

The order of the questions matters:

1. Is this one of the agent's tools, and is the file one of the project's?
2. A verdict or a report: is it backed by the record?
3. Is everything done already? Then only a report is left.
4. Is it a repeat? (`src/dep_doctor/guards.py::121`)
5. An edit: does the brief cover the result? (`src/dep_doctor/guards.py::151`)
6. A review: is the work ready for one? (`src/dep_doctor/guards.py::195`)

A repeat is the same call in the same situation: same files, same decision on the code, same readiness for review. The third one is refused. After three refusals the run ends, with both `continue_: False` and a denial, because the first alone would still let that call run.

`--without NAME` switches a guard off (`src/dep_doctor/guards.py::28`). It exists so that the failures can be watched.

## 6. The tools

`make_server` (`src/dep_doctor/tools.py::44`) serves three tools in this process:

- `run_tests` (`src/dep_doctor/tools.py::52`) records the result for the version that was tested. If the files changed during the run, nothing is recorded.
- `ask_owner` (`src/dep_doctor/tools.py::67`) asks one fixed question. The program words it, and the agent only adds its reason. A yes or no goes into the brief. No answer stays no answer.
- `file_verdict` (`src/dep_doctor/tools.py::86`) records a review, if the files are still the ones that were reviewed.

`Person` (`src/dep_doctor/person.py::10`) is the seam for whoever answers, and `ProjectChecks` (`src/dep_doctor/checks.py::34`) for how tests are run.

## 7. The reviewer

The reviewer is a subagent with two tools, `Read` and `file_verdict`. Its task is written by the program (`src/dep_doctor/guards.py::195`): the request, the names of the changed files and the diff. What the agent wrote in its own call is thrown away.

- A verdict counts only after the reviewer opened every changed file (`src/dep_doctor/guards.py::229`). `PostToolUse` keeps the list, and runs only for reads that worked.
- One review at a time, and one per version of the files. So asking again can't replace an objection.
- The agent receives the verdict on record, not the reviewer's closing words (`src/dep_doctor/guards.py::251`).

## 8. The end of a run

| How it ends | What the program does |
|---|---|
| A report "finished" | The hook has checked it. The program checks again and delivers |
| A report "blocked" | Nothing is delivered, even if the record is complete. The agent can hold its work back |
| Plain text | Up to three reminders with the open items (`src/dep_doctor/guards.py::271`), then the record decides |
| Turn limit, budget, too many bad reports, a stop for repeating | The record decides |

"The record decides" means: deliver if nothing is open, and otherwise leave the project alone, list what is open and exit with 1.

## 9. Recording a run

A record is optional (`DEP_DOCTOR_RECORDS_RUNS`). The package `runlog` writes it. It knows nothing about pins or reviews, and `dep_doctor` tells it what it needs through a small protocol, `Probe` (`src/runlog/recorder.py::63`): a version of the files, the files, and what is still open.

```mermaid
flowchart LR
    H["hooks"] --> R["Recorder"]
    M["message stream"] --> R
    F["facts from the program"] --> R
    R -- "one line per event" --> E[("events.jsonl")]
    R -- "after each event" --> U["rules"]
    U -- "finding" --> E
    U -- "finding" --> L[("errors.jsonl")]
    C["CLI's request files"] -- "read once, cleaned, deleted" --> K[("calls.jsonl")]
    R -- "contents, by hash" --> B[("blobs/")]
    C --> B
```

There are three ears, because none of them hears everything:

| Source | Only here | Where |
|---|---|---|
| Hooks | What a guard decided, and why. A subagent's last words | `src/runlog/recorder.py::180` |
| Message stream | Calls that the CLI turned down by itself. Thinking. Checkpoints. The result | `src/runlog/recorder.py::304` |
| Facts | Test results, verdicts, answers, whether the brief covers an edit | `src/runlog/recorder.py::144` |

- `wrap` puts a listener at the hooks for tool calls and subagents, and wraps the guards' own hooks, so a decision is written down together with its reason. The listener for tool calls is registered with `on_failure="block"`: a call that can't be written down doesn't happen.
- The model's answers come from the CLI itself, which writes each request before sending it, and each answer (`src/runlog/calls.py::24`). Its files hold secrets, so `close()` (`src/runlog/recorder.py::165`) runs in a `finally` (`src/dep_doctor/fix.py::118`), cleans them and deletes them.
- The CLI blanks out thinking text in those files. `ingest` puts it back from the message stream, matched by its signature.
- The run id has 32 hex digits, so it can serve as an OpenTelemetry trace id (`src/dep_doctor/agent.py::66`).

With `--observe`, guards write down what they would refuse, and let it happen (`src/dep_doctor/guards.py::111`). The limits on tools and files stay in force, and nothing is delivered.

## 10. A record on disk

`RunLog` is the protocol (`src/runlog/store.py::22`), and `FolderRunLog` keeps one folder per run (`src/runlog/store.py::46`):

| File | Holds |
|---|---|
| `events.jsonl` | One event per line, in the order this program saw them (`src/runlog/events.py::154`) |
| `calls.jsonl` | One line per answered request: conversation, position, a fingerprint for each part (`src/runlog/events.py::174`) |
| `blobs/` | Requests, answers, tool results and files, each stored once under its hash |
| `lock` | Held while the program writes. The system lets go of it when the program dies |

`errors.jsonl` lies beside the folders and gets one line per finding (`src/runlog/errors.py::29`).

- **Who can read it:** folders are made with mode 0700, and they can't lie inside the project (`src/dep_doctor/fix.py::94`).
- **What is taken out:** the program's own key and test variables, and common shapes of keys (`src/runlog/redact.py::28`). It can't recognise a password in an ordinary sentence.
- **How long it stays:** 14 days by default. The next recorded run deletes what is older (`src/runlog/store.py::153`).

## 11. Finding failures

A rule is a function from events to findings (`src/runlog/rules.py::17`). The same rules run after every event of a live run, and later over a stored one with `runs check`. General ones are in `src/runlog/rules.py`, and those that know this job in `src/dep_doctor/failures.py`. Each code is reported once per run (`src/runlog/rules.py::21`).

A finding becomes an error line through a table that says what to do about it (`src/dep_doctor/failures.py::107`, `src/runlog/errors.py::97`). `tests/integration/test_findings.py` shows for each failure how much the record has to know before a rule can see it.

A program that is killed can't report itself. The next recorded run closes its record and writes `RUN_CUT_OFF`, also for a cancelled run (`src/dep_doctor/again.py::81`).

## 12. Playing a run again

```mermaid
flowchart TB
    REC[("record")] -- "files at the start" --> NEW["a rebuilt copy in a temporary folder"]
    REC -- "model answers" --> S["ReplayServer"]
    REC -- "test results, owner's answers" --> T["RecordedChecks, RecordedPerson"]
    CLI["CLI, hooks, guards, edits: all real"] -- "request" --> S
    S -- "same as recorded: the answer" --> CLI
    S -- "different: stop" --> CLI
    NEW & T --> CLI
    CLI --> R2[("a second record")]
    REC & R2 --> D["first difference"]
```

`play` (`src/dep_doctor/again.py::232`) starts the same program again with four parts swapped out:

- **The project** is rebuilt from the record (`src/dep_doctor/again.py::224`). The one you ran it on is never opened.
- **The model** is `ReplayServer` (`src/runlog/replay.py::62`), on a free port of this machine. `ReplayRunner` (`src/dep_doctor/again.py::175`) points the CLI at it, with a fake key, and switches off every other provider that the shell may have set (`src/dep_doctor/again.py::50`).
- **The project's tests** are looked up by the version of the files (`src/dep_doctor/again.py::127`).
- **The owner** gives the recorded answers in order (`src/dep_doctor/again.py::153`).

An answer is found by its place: which conversation, and how many answers that conversation has had. Subagents run side by side, so `Conversations` (`src/runlog/wire.py::105`) tells conversations apart by what the request repeats, and not by the order of arrival. Then five parts of the request are compared with the recorded ones (`src/runlog/wire.py::57`): settings, system prompt, tools, the CLI's own notes, and messages. At the first difference the server stops with HTTP 403, because the CLI sends most other refusals again with a changed request.

`--accept PART` plays on although that part has changed. `--enforce` turns observing guards into refusing ones. `runs fork --at C:N` plays up to that answer and then passes requests on to the live model.

`first_difference` (`src/runlog/compare.py::64`) compares the two records call by call.

## 13. Checkpoints, and what a kill leaves behind

- **Files:** `files_at` (`src/dep_doctor/again.py::107`) rebuilds them as they were after any step. `runs files RUN --at STEP --into FOLDER` writes them to a new folder.
- **Conversation:** each `checkpoint` event holds the session and message ids that the SDK's `resume` and `resume_session_at` take (`src/runlog/events.py::99`). This program only records them.
- **After a kill:** `events.jsonl` is complete but for perhaps its last line, and the CLI's request files are still there. `read_in` (`src/dep_doctor/again.py::74`) finishes the record when it's opened for a replay.

## 14. Which failure is answered where

The codes are from the MAST taxonomy in "Why Do Multi-Agent LLM Systems Fail?".

| Failure | Answered by |
|---|---|
| FM-1.1 Disobeys the task | `change_problem`, before each edit and again at the end |
| FM-1.2 Disobeys its role | The tool lists at the top of `before_tool` |
| FM-1.3 Repeats steps | `_check_repeat` |
| FM-1.5 Doesn't know when to stop | The third question in `before_tool` |
| FM-2.2 Doesn't ask | `may_edit_code=None`, and `ask_owner` |
| FM-2.4 Withholds information | The reviewer's task is written by the program |
| FM-2.5 Ignores another agent | An objection is an open item |
| FM-2.6 Says one thing, does another | `report_problem` |
| FM-3.1 Stops too early | `report_problem` and `before_stop` |
| FM-3.2 No check | No finish without a test result and a review |
| FM-3.3 Wrong check | Results are tied to one version of the files |

FM-1.4 and FM-2.1 (lost or restarted conversations) don't have a guard. They do less harm here, because the state isn't in the conversation. FM-2.3 (drifting off) is only caught where it leads to a change or a repeat.

## 15. What this does not protect against

- **Weak tests.** A result is only as good as the project's tests.
- **A reviewer that opens files and doesn't think.** The program sees that a file was opened, not that it was understood. It also counts a read of a single line, or one in the same turn as the verdict.
- **A wrong request.** The guards hold the agent to the brief, whatever it says.
- **Code that runs in tests.** The project's tests run with your user's rights, on a copy.
- **Secrets in ordinary text.** The record holds what the agent read. Taking out known secrets and common shapes doesn't catch everything. The CLI also keeps its own transcript under `~/.claude/projects`, and this program doesn't clean that.
- **Wrong conclusions from a replay.** It shows what this program does with those answers. What a model would answer today is another question.
- **A project that needs a link or a `.env` file for its tests.** Those are left out of the copy.

## 16. Testing

The offline tests run the real CLI against `tests/scripted_api.py`. `tests/scripts.py` holds the bad habits as lists of turns, and `tests/show.py` prints a run without and with a guard. `FakeChecks` plays the example's tests by reading two files. `tests/recordings.py` records the ten failures with observing guards, and `tests/kept/` holds one such record as a regression test. After raising the SDK's version, `python -m tests.rerecord` makes it again. The test marked `network` runs the same good script with the real packages, and `test_live_fix.py` uses the real model.

## 17. Pinned versions

See `pyproject.toml` and `uv.lock`. `tests/integration/test_sdk_facts.py` covers what the guards and the recorder assume about claude-agent-sdk 0.2.200 and its CLI 2.1.353. Run it first after raising the pin.
