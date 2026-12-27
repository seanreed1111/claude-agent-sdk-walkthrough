# dep-doctor guards architecture

How the fixing agent is kept honest: what the program remembers, where it checks, and what happens when a run ends. Code references use `path::line`.

## Contents

1. [The big picture](#1-the-big-picture)
2. [The brief](#2-the-brief)
3. [The workspace](#3-the-workspace)
4. [The job and its open items](#4-the-job-and-its-open-items)
5. [The guards](#5-the-guards)
6. [The tools](#6-the-tools)
7. [The reviewer](#7-the-reviewer)
8. [The end of a run](#8-the-end-of-a-run)
9. [Which failure is answered where](#9-which-failure-is-answered-where)
10. [What this does not protect against](#10-what-this-does-not-protect-against)
11. [Testing](#11-testing)
12. [Pinned versions](#12-pinned-versions)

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

- `run_fix` (`src/dep_doctor/cli.py::101`) builds everything, runs the agent once and makes the final decision.
- `build_options` (`src/dep_doctor/agent.py::52`) is the one place with `ClaudeAgentOptions`.
- The runner closes the run at the first result (`src/dep_doctor/runner.py::21`), because a subagent could otherwise keep spending after the budget is gone.

## 2. The brief

`Brief` (`src/dep_doctor/contracts.py::32`) is the request as data: the pins to move, and whether the code may be edited. `may_edit_code` has three values. `None` means that nobody has decided, and no code treats it as a yes.

`brief_problem` (`src/dep_doctor/brief.py::19`) refuses a request that could never be met before the model is called. `change_problem` (`src/dep_doctor/brief.py::40`) judges a changed file against the file as the job started, so going back is never a problem. For `pyproject.toml` it rebuilds the file from the allowed changes alone and compares the text (`src/dep_doctor/brief.py::61`).

## 3. The workspace

The agent works on a copy (`src/dep_doctor/workspace.py::48`). Links and files named like `.env` are never copied (`src/dep_doctor/workspace.py::18`), so there is no secret to read. The program says which files it left out.

`state()` (`src/dep_doctor/workspace.py::75`) is a fingerprint of all files. It is the key for everything the program knows about them. `deliver()` (`src/dep_doctor/workspace.py::98`) writes the changed files back, unless the project changed in the meantime.

## 4. The job and its open items

`Job` (`src/dep_doctor/job.py::18`) holds the brief, the workspace, the test results and the reviews. Results and reviews are stored per version of the files, so an edit makes them out of date without any extra code.

`open_items()` (`src/dep_doctor/job.py::29`) is the only definition of done. The guards, the report check and the final decision all use it. Its texts are the program's own words, because the Stop hook sends them to the model as an instruction.

`report_problem` (`src/dep_doctor/job.py::60`) compares a report with the record. "Finished" needs an empty list. "Blocked" needs a reason that the record shows, except for `cannot_do_it`.

## 5. The guards

`Guards` (`src/dep_doctor/guards.py::50`) is a set of hooks that share one job. All refusals before a call go through one `PreToolUse` hook (`src/dep_doctor/guards.py::68`), because hooks on the same event run side by side and couldn't rely on each other. It is registered with `on_failure="block"` (`src/dep_doctor/guards.py::252`), so a bug in a guard refuses the call.

The order of the questions matters:

1. Is this one of the agent's tools, and is the file one of the project's?
2. A verdict or a report: is it backed by the record?
3. Is everything done already? Then only a report is left.
4. Is it a repeat? (`src/dep_doctor/guards.py::101`)
5. An edit: does the brief cover the result? (`src/dep_doctor/guards.py::128`)
6. A review: is the work ready for one? (`src/dep_doctor/guards.py::162`)

A repeat is the same call in the same situation: same files, same decision on the code, same readiness for review. The third one is refused. After three refusals the run ends, with both `continue_: False` and a denial, because the first alone would still let that call run.

`--without NAME` switches a guard off (`src/dep_doctor/guards.py::28`). It exists so that the failures can be watched.

## 6. The tools

`make_server` (`src/dep_doctor/tools.py::44`) serves three tools in this process:

- `run_tests` (`src/dep_doctor/tools.py::52`) records the result for the version that was tested. If the files changed during the run, nothing is recorded.
- `ask_owner` (`src/dep_doctor/tools.py::66`) asks one fixed question. The program words it, and the agent only adds its reason. A yes or no goes into the brief. No answer stays no answer.
- `file_verdict` (`src/dep_doctor/tools.py::84`) records a review, if the files are still the ones that were reviewed.

`Person` (`src/dep_doctor/person.py::10`) is the seam for whoever answers, and `ProjectChecks` (`src/dep_doctor/checks.py::34`) for how tests are run.

## 7. The reviewer

The reviewer is a subagent with two tools, `Read` and `file_verdict`. Its task is written by the program (`src/dep_doctor/guards.py::162`): the request, the names of the changed files and the diff. What the agent wrote in its own call is thrown away.

- A verdict counts only after the reviewer opened every changed file (`src/dep_doctor/guards.py::194`). `PostToolUse` keeps the list, and runs only for reads that worked.
- One review at a time, and one per version of the files. So asking again can't replace an objection.
- The agent receives the verdict on record, not the reviewer's closing words (`src/dep_doctor/guards.py::216`).

## 8. The end of a run

| How it ends | What the program does |
|---|---|
| A report "finished" | The hook has checked it. The program checks again and delivers |
| A report "blocked" | Nothing is delivered, even if the record is complete. The agent can hold its work back |
| Plain text | Up to three reminders with the open items (`src/dep_doctor/guards.py::236`), then the record decides |
| Turn limit, budget, too many bad reports, a stop for repeating | The record decides |

"The record decides" means: deliver if nothing is open, and otherwise leave the project alone, list what is open and exit with 1.

## 9. Which failure is answered where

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

## 10. What this does not protect against

- **Weak tests.** A result is only as good as the project's tests.
- **A reviewer that opens files and doesn't think.** The program sees that a file was opened, not that it was understood. It also counts a read of a single line, or one in the same turn as the verdict.
- **A wrong request.** The guards hold the agent to the brief, whatever it says.
- **Code that runs in tests.** The project's tests run with your user's rights, on a copy.
- **A project that needs a link or a `.env` file for its tests.** Those are left out of the copy.

## 11. Testing

The offline tests run the real CLI against `tests/scripted_api.py`. `tests/scripts.py` holds the bad habits as lists of turns, and `tests/show.py` prints a run without and with a guard. `FakeChecks` plays the example's tests by reading two files. The test marked `network` runs the same good script with the real packages, and `test_live_fix.py` uses the real model.

## 12. Pinned versions

See `pyproject.toml` and `uv.lock`. `tests/integration/test_sdk_facts.py` covers what the guards assume about claude-agent-sdk 0.2.200 and its CLI 2.1.353. Run it first after raising the pin.
