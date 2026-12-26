# dep-doctor review architecture

How the review team is put together: what each agent may do, what is checked at every hand-off, and what happens when something goes wrong. Code references use `path::line`.

## Contents

1. [The big picture](#1-the-big-picture)
2. [The contracts](#2-the-contracts)
3. [The desk](#3-the-desk)
4. [Checks a schema can't make](#4-checks-a-schema-cant-make)
5. [Route 1: subagents and hooks](#5-route-1-subagents-and-hooks)
6. [Route 2: one run per specialist](#6-route-2-one-run-per-specialist)
7. [The final review](#7-the-final-review)
8. [Every limit, and what it ends](#8-every-limit-and-what-it-ends)
9. [Ending a run](#9-ending-a-run)
10. [What this does not protect against](#10-what-this-does-not-protect-against)
11. [Testing seams](#11-testing-seams)
12. [Pinned versions](#12-pinned-versions)

## 1. The big picture

A supervisor asks specialists about packages. It never passes their data along itself: every task and every outcome goes through the desk, the program's own record.

```mermaid
flowchart TB
    subgraph py [Python process: dep-doctor review]
      CLI[run_review] --> DESK[(Desk)]
      HOOKS[Handoffs hooks] --> DESK
      FILE[filing tools, MCP server 'desk'] --> DESK
      SRC[look-up tools, MCP server 'sources']
      TEAM[ClaudeTeam.ask] --> DESK
    end
    subgraph one [route 1: one Claude Code process]
      SUP[supervisor] -- Agent tool --> SUBS[three kinds of subagent]
    end
    subgraph many [route 2: one process per task]
      RUN[specialist run]
    end
    SUP & SUBS --> HOOKS
    SUBS --> FILE
    SUBS & RUN --> SRC
    TEAM --> RUN
    SRC --> WEB[(pypi.org, raw.githubusercontent.com)]
```

- `run_review` (`src/dep_doctor/cli.py::80`) lists the outdated pins with ordinary code, `find_upgrades` (`src/dep_doctor/pins.py::34`), builds the desk, and starts one of the supervisors.
- `SPECIALISTS` (`src/dep_doctor/specialists.py::39`) is the one place that says what each role is for and which tools it has.
- `plain.py` is the starting point of the post, with no contracts: `build_plain_options` (`src/dep_doctor/plain.py::22`).

## 2. The contracts

All in `contracts.py`. Every model is strict: no unknown fields, no text where a number belongs, no changes afterwards (`src/dep_doctor/contracts.py::22`).

| Direction | Model | Written by |
|---|---|---|
| supervisor to program | `Assignment` (`src/dep_doctor/contracts.py::31`) | the supervisor: a package and an optional focus |
| program to specialist | `SecurityTask`, `ChangesTask`, `UsageTask` (`src/dep_doctor/contracts.py::56`) | the program, from what it knows |
| specialist to program | `Filing[R]` (`src/dep_doctor/contracts.py::180`), holding a report or a `Failed` (`src/dep_doctor/contracts.py::130`) | the specialist |
| program to supervisor | the same outcome, or a `Lost` (`src/dep_doctor/contracts.py::152`) | the program |
| supervisor to program | `Review` (`src/dep_doctor/contracts.py::220`) | the supervisor |

`next_step` on `Failed` and `Lost` is a computed field. It follows from `kind`, so a specialist can't claim that a retry would help, and the two can't contradict each other. It is in the JSON the supervisor reads and not in the schema a specialist fills in.

`json_schema()` (`src/dep_doctor/contracts.py::226`) removes Pydantic's `discriminator` keyword, which the CLI refuses in an `output_format` schema. The union sits inside an object because the API doesn't accept a union at the top level of a tool's schema.

## 3. The desk

`Desk` (`src/dep_doctor/desk.py::46`) records one `Case` per task: role, task, outcome, and how often an answer was rejected.

- `assign()` (`src/dep_doctor/desk.py::69`) turns an `Assignment` into a complete task, or raises `Refused` with a sentence for the supervisor. The usage task gets the breaking changes straight from the filed changes report, so the supervisor never copies them.
- `complete()` (`src/dep_doctor/desk.py::76`) does that work without opening a case, so the hook can count a refusal as a try.
- `_refuse_pointless_repeats()` (`src/dep_doctor/desk.py::92`) applies `next_step`: no repeat of a finished or hopeless task, a reworded focus where the task was unclear, and two attempts at most.
- `read()` (`src/dep_doctor/desk.py::124`) checks an answer and counts rejections. `file()` (`src/dep_doctor/desk.py::150`) records the outcome. `close()` (`src/dep_doctor/desk.py::143`) runs when the review ends and files a `Lost: cut_off` for anyone still working.

## 4. Checks a schema can't make

`read_filing()` (`src/dep_doctor/evidence.py::75`) validates with Pydantic and then compares the report with the world (`src/dep_doctor/evidence.py::92`): it has to be about the task's package, the look-up it rests on has to have worked, a breaking change has to fall between the two versions, and every line of code a usage report quotes has to be in the project, at that line, word for word (`src/dep_doctor/evidence.py::131`). `Lookups` (`src/dep_doctor/evidence.py::46`) knows which look-ups worked, from a `PostToolUse` hook that only runs for calls that succeeded. So a specialist whose changelog request failed can't report "nothing breaks". Messages come from Pydantic without the rejected input (`src/dep_doctor/evidence.py::37`).

## 5. Route 1: subagents and hooks

`build_subagent_options()` (`src/dep_doctor/subagents.py::86`) sets up one run. `Handoffs` (`src/dep_doctor/handoffs.py::114`) holds what makes its hand-offs strict:

| When | Hook | What it does |
|---|---|---|
| before every tool call | `before_tool` (`src/dep_doctor/handoffs.py::125`) | allows each agent only its own tools, by `agent_type` |
| before `Agent` | `_check_assignment` (`src/dep_doctor/handoffs.py::166`) | validates the prompt and replaces it with the complete task; drops a `model` the supervisor tried to set |
| before `file_*` | `_check_filing` (`src/dep_doctor/handoffs.py::193`) | validates the report or failure, counts tries, ends them after `max_tries` |
| before `StructuredOutput` | `check_review` (`src/dep_doctor/handoffs.py::64`) | see [section 7](#7-the-final-review) |
| after a look-up | `after_lookup` (`src/dep_doctor/handoffs.py::153`) | remembers which specialist found out what |
| a subagent stops | `hold_until_filed` (`src/dep_doctor/handoffs.py::234`) | sends it back up to three times if it filed nothing |
| after `Agent` | `settle` (`src/dep_doctor/handoffs.py::251`) | files a `Lost` if nothing was filed, and replaces the subagent's closing text with the outcome on file |
| `Agent` failed | `settle_crash` (`src/dep_doctor/handoffs.py::273`) | files a `Lost` after an API error and tells the supervisor |

A filing tool's own code (`src/dep_doctor/handoffs.py::220`) only records. It can't see which subagent called it, and the SDK's JSON Schema check runs before it. The hook sees both the caller and the raw input.

Two environment settings matter as much as the hooks (`src/dep_doctor/subagents.py::51`): `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS` makes the supervisor wait, so `PostToolUse` sees the report and not "launched", and `CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS` leaves only our three roles.

## 6. Route 2: one run per specialist

`ClaudeTeam.ask()` (`src/dep_doctor/team.py::80`) gives each task its own run with `output_format`, so the CLI itself insists on an answer in the schema. A `PreToolUse` hook on `StructuredOutput` adds Pydantic and the fact checks while the agent can still correct itself (`src/dep_doctor/team.py::122`). A bad ending never raises: `_lost()` (`src/dep_doctor/team.py::167`) turns each one into a `Lost`.

`consult()` (`src/dep_doctor/team.py::180`) is one assignment and one outcome on file. Two supervisors use it:

- `review_in_python()` (`src/dep_doctor/team.py::191`): a task group per package. It retries when `next_step` says so.
- `make_team_server()` (`src/dep_doctor/team.py::226`): the same call as three MCP tools for an agent supervisor, `build_team_options()` (`src/dep_doctor/team.py::253`). The tools are marked read-only because Claude Code runs only such calls side by side.

## 7. The final review

`review_problem()` (`src/dep_doctor/review.py::53`) accepts a review only if it decides on every package once, repeats the filed severity (or `unknown`), and is no bolder than `boldest_action()` (`src/dep_doctor/review.py::27`) allows. A missing report allows nothing but `hold`. `decide()` (`src/dep_doctor/review.py::71`) writes the same review without a model; the Python supervisor uses it, and so does the CLI when an agent supervisor ends without a usable answer.

## 8. Every limit, and what it ends

| Limit | Where it is set | What it counts | At the limit |
|---|---|---|---|
| tries for a bad `Agent` or `ask_*` call | `Tries` (`src/dep_doctor/handoffs.py::77`) | refused calls in a row for one role; the limit is three times the number of packages | the role is closed, and the final review may do without it |
| tries for a subagent's report | `_check_filing` (`src/dep_doctor/handoffs.py::193`) | rejected filings per task | `Lost: invalid_report` |
| tries for structured output | `MAX_STRUCTURED_OUTPUT_RETRIES` in `base_options` (`src/dep_doctor/subagents.py::51`) | invalid answers in one run, in total | `error_max_structured_output_retries` |
| attempts per task | `Desk.max_attempts` (`src/dep_doctor/desk.py::47`) | assignments of the same work | `Refused` |
| `max_turns`, `maxTurns` | the two option builders | turns of that one agent | `error_max_turns`, or `Lost: turn_limit` |
| `max_budget_usd` | the option builders and `ClaudeTeam` | dollars in one run, subagents included | `error_max_budget_usd`, or `Lost: budget` |
| time | `ClaudeTeam.ask`, route 2 only | seconds per specialist | `Lost: timed_out` |

## 9. Ending a run

`SdkRunner` (`src/dep_doctor/runner.py::21`) uses `ClaudeSDKClient` and stops at the first result. Reading on with `query()` after a budget error, with hooks or an in-process MCP server in place, kept a subagent working in our tests for as long as we watched. `test_reading_on_after_a_budget_error_keeps_the_subagent_spending` pins that down.

## 10. What this does not protect against

- **A wrong but plausible report.** The program checks that a quoted line exists. It can't check that nothing was missed, or that a change was described fairly. Advisory ids are checked for shape only.
- **A misleading changelog or advisory.** Text from other people reaches the specialists, and short pieces of it reach the supervisor in fields such as `matters_when`. The limits on length and the final check bound the damage: advice can get more careful than it should be, and bolder only if a report is wrong.
- **Changes nobody wrote down.** The review knows what a changelog says. Run your tests after an upgrade.
- **Overshoot.** A budget is checked between responses, so answers already being written still cost money. In route 2, specialists that start together each see the same remaining budget. A run that ends without a result counts with its whole budget, and the cost line then says "at most".

## 11. Testing seams

- `AgentRunner` (`src/dep_doctor/runner.py::15`), `Team` (`src/dep_doctor/team.py::56`), `Sources` (`src/dep_doctor/sources.py::63`) and `ApiKeyProvider` (`src/dep_doctor/keys.py::16`) are Protocols.
- `tests/scripted_api.py` plays the model. `Cast` in `tests/fakes.py` gives each role its own script, because subagents run side by side and share one API.
- `tests/integration/test_sdk_facts.py` tests the SDK, not this code. Run it first after raising a pin.

## 12. Pinned versions

claude-agent-sdk 0.2.200 (Claude Code CLI 2.1.353), pydantic 2.14.4, pydantic-settings 2.16.4, httpx2 2.18.1, packaging 26.4, anyio 4.16.0, uv 0.14.0, pytest 9.2.0, ruff 0.17.8, mypy 2.5.0.
