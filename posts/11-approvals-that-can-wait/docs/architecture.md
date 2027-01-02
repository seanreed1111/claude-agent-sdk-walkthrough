# approvals-that-wait architecture: a payment that waits for a person, and the lab that plays the days

How the finished code puts a tool call on hold and goes on with it later, how the lab plays a week for free, and how the checks judge your version. Written for claude-agent-sdk 0.2.205 (Claude Code CLI 2.1.358). Code references use `path::line`.

## Contents

1. [The big picture](#1-the-big-picture)
2. [The finished code](#2-the-finished-code)
3. [The way of a payment](#3-the-way-of-a-payment)
4. [The approval book](#4-the-approval-book)
5. [The bank](#5-the-bank)
6. [The office](#6-the-office)
7. [The lab](#7-the-lab)
8. [How a day is played](#8-how-a-day-is-played)
9. [The played model and the played owner](#9-the-played-model-and-the-played-owner)
10. [The jobs and the judge](#10-the-jobs-and-the-judge)
11. [The checks](#11-the-checks)
12. [The `lesson` command](#12-the-lesson-command)
13. [What this can't show](#13-what-this-cant-show)
14. [Pinned versions](#14-pinned-versions)

## 1. The big picture

Two things outlive a run: the session file that Claude Code writes, and the approval book. The open call is in the first, and the yes is in the second. Your code joins them by the id of the call.

```mermaid
flowchart TB
    subgraph py [your Python process, a new one each day]
      CODE["start, resume, gate, pay_invoice"] --> QUERY["office.query: the SDK"]
    end
    subgraph disk [on disk]
      SESSION[("session file:<br/>the open call")]
      BOOK[("approval book:<br/>question and answer")]
    end
    QUERY <--> CLI["Claude Code CLI, sealed environment"]
    CLI <--> SESSION
    CLI <-- "POST /v1/messages" --> API["ScriptedApi on 127.0.0.1"]
    API --> MODEL[PlayedModel]
    CODE <--> BOOK
    OWNER["played owner"] <--> BOOK
    CODE --> BANK[("InMemoryBank")]
    JUDGE["problem()"] --> BANK
```

| Part | File |
|---|---|
| The code after each step | `src/approvals_that_wait/answers/step_0.py` to `step_6.py` |
| What no step changes | `agent.py`, `bank.py`, `book.py`, `config.py` |
| The lab | `lab.py`, `scripted_api.py`, `played_model.py`, `what_was_sent.py`, `jobs.py` |
| The command line | `cli.py`, `load.py` |

## 2. The finished code

- `_gate` (`src/approvals_that_wait/answers/step_6.py::78`) makes the PreToolUse hook. `decide` (`src/approvals_that_wait/answers/step_6.py::81`) holds the rules, and `gate` (`src/approvals_that_wait/answers/step_6.py::95`) turns every exception into a `"defer"`. Before anything else, `_what_is_wrong` (`src/approvals_that_wait/answers/step_6.py::68`) finds a call that no answer could repair, and it's denied. An uncaught exception would take the hook out of the decision, and an allowed tool would run.
- `pay_invoice` (`src/approvals_that_wait/answers/step_6.py::40`) looks at the invoice once more and then pays. There's no `await` between the look and the call of the bank.
- `_question` (`src/approvals_that_wait/answers/step_6.py::51`) writes what the owner reads, from the input of the call and the name that the bank has.
- `_run` (`src/approvals_that_wait/answers/step_6.py::106`) is one run of the agent, the same for the first day and for later ones, so the gate can't be forgotten on one of them. It doesn't allow the tool anywhere else: `permission_mode="dontAsk"` refuses what the gate doesn't let through. If a call is left waiting, it goes into the book. If the run ends without any `ResultMessage`, no call was open any more, and it raises.
- `start` (`src/approvals_that_wait/answers/step_6.py::132`) begins a session. `resume` (`src/approvals_that_wait/answers/step_6.py::137`) takes each answered question, goes on without a prompt (`_no_prompt`, `src/approvals_that_wait/answers/step_6.py::127`), and then closes or releases it. If the run raises, the question stays `taken`, and the next answer gets its turn.

Limits of this design:

- If `ask` fails on the first day, a call waits and nobody knows about it. Running the mail again would repeat its small payments. Going on with the session and no prompt brings the call back.
- After a cut-off, `release` doesn't help, because the session has noted the call as ended. A payment that hasn't left needs a new request.
- One invoice in two mails is two calls, and each can get a yes.
- `take` guards the book. A payment made by hand on the same day isn't noticed, because the bank's list is a day old.
- A question that stays `taken` is settled by a person. `lesson run` lists it, and nothing else does.
- Small payments aren't added up.

## 3. The way of a payment

```mermaid
sequenceDiagram
    participant C as your code
    participant S as SDK and CLI
    participant B as book
    participant O as owner
    Note over C,S: Monday
    C->>S: query(mail, session_id)
    S->>C: gate(call, id)
    C->>B: find(id): nothing
    C-->>S: defer
    S-->>C: ResultMessage.deferred_tool_use
    C->>B: ask(id, session, question)
    O->>B: answer(id, yes)
    Note over C,S: Tuesday, a new process
    C->>B: answered(), take(id)
    C->>S: query(no prompt, resume=session)
    S->>C: gate(the same call, the same id)
    C->>B: find(id): yes, one day old
    C-->>S: allow
    S->>C: pay_invoice
    C-->>S: Paid.
    S-->>C: ResultMessage
    C->>B: close(id)
```

What decides about a call, in 0.2.205:

| The hook | Tool in `allowed_tools` | Tool not in it, `dontAsk` |
|---|---|---|
| says `"allow"` | runs | runs |
| says `"deny"` | refused, with your reason | refused, with your reason |
| says `"defer"` | waits | waits |
| raises | **runs** | refused |
| isn't there | **runs** | refused |
| takes longer than its `timeout` | refused | refused |

In a run with a prompt, a call that's deferred again is lost: the model reads "Tool result missing", and no later run brings it back. That's why `resume` sends none.

Only one call can wait in a session. If the model makes several at once and the hook defers them all, the first one waits, and the others are answered with "Make it again after that one finishes."

## 4. The approval book

`ApprovalBook` (`src/approvals_that_wait/book.py::44`) is the protocol that your code uses. `SqliteBook` (`src/approvals_that_wait/book.py::89`) is the implementation. Each call opens the file, does one statement and is done, so several processes can share it.

| `state` | `answer` | Meaning |
|---|---|---|
| `waiting` | none | The owner hasn't answered |
| `waiting` | yes or no | `answered()` returns it |
| `taken` | yes or no | A program is on it, or died on it |
| `done` | yes or no | Settled |

`take` (`src/approvals_that_wait/book.py::138`) is a single `UPDATE ... WHERE state = 'waiting'`, and the number of changed rows says who was first. `ask` uses `INSERT OR IGNORE`, so a call that's deferred again keeps its question and its answer.

`breaks_for` is for the lab: the next look at one of these sessions raises the exception that stands there, once.

## 5. The bank

`Bank` (`src/approvals_that_wait/bank.py::34`) is the protocol, and `InMemoryBank` (`src/approvals_that_wait/bank.py::42`) the implementation. It has three bad habits on purpose:

- It pays twice if it's told twice.
- It doesn't know the amount of an invoice, so it can't notice a wrong one.
- Its list is brought up to date by `night()` (`src/approvals_that_wait/bank.py::64`). A payment of today doesn't show.

`pay` books the payment first and comes back 0.3 seconds later. That's the gap in which the lab stops your program in the `crash` job.

## 6. The office

`Office` (`src/approvals_that_wait/agent.py::28`) is what your functions get. `shared_options` (`src/approvals_that_wait/agent.py::50`) has the options that every run shares: no built-in tools, no settings from your machine, limits on turns and money. `Query` (`src/approvals_that_wait/agent.py::19`) is the signature of `claude_agent_sdk.query`, so the live test passes in the real one.

`Approvals` (`src/approvals_that_wait/agent.py::38`) is the protocol of your file. `load_approvals` (`src/approvals_that_wait/load.py::22`) makes a new module each time it's called, which is how the lab plays a restart.

## 7. The lab

`Lab` (`src/approvals_that_wait/lab.py::46`) keeps one home folder for all days of a job, because the sessions have to be there on the next one. `seal` (`src/approvals_that_wait/lab.py::61`) ties the options to it:

- The CLI is started by a small script with `env -i`, because `ClaudeAgentOptions.env` only adds to what your shell has exported. Your key and your settings can't get in.
- On a resume, it adds `--await-initialize`. The SDK does that by itself when it runs its own CLI: the CLI then reads your hooks before it picks up an open call. The script hides from the SDK that this is its own CLI.
- The run gets 30 turns and no budget. The CLI puts a price on the made-up tokens, and a budget would end a free run for money that nobody spends.

`play` (`src/approvals_that_wait/lab.py::280`) plays one job and returns `Played` (`src/approvals_that_wait/lab.py::127`): the bank, the questions, what happened on which day, and the last words of each session. With `loses_hooks`, every resumed run is started without your hooks.

## 8. How a day is played

`_Days` (`src/approvals_that_wait/lab.py::145`) goes through the days of a job. In the daytime (`src/approvals_that_wait/lab.py::171`) it calls `start` for every mail at once on the first day, and `resume` on every other day, in as many copies as the job says. The day ends when all of them have come back. If nothing has happened for `QUIET` seconds and a question is open, your program is only waiting, and it's stopped like by a restart.

In the evening (`src/approvals_that_wait/lab.py::236`) the owner answers, the bank brings its list up to date, and suppliers cancel what they want to cancel.

Some days of a job are special. On one the book can't be read for a moment, on one a session file is deleted, and on one your program is stopped as soon as a payment has left. After that, the same day is played again, so the bank's list can't help.

## 9. The played model and the played owner

`PlayedModel` (`src/approvals_that_wait/played_model.py::35`) has no memory. `reply` (`src/approvals_that_wait/played_model.py::42`) finds the invoices in the mail and works out the next calls from the request alone. `_next_amount` (`src/approvals_that_wait/played_model.py::65`) has its few rules: an amount in an error replaces its own, "again" or "retry" repeats the call, anything else ends it. Four tries at most. `read_amount` (`src/approvals_that_wait/played_model.py::27`) misreads `1.200,00`. With `says_something_else`, its words name 10 dollars, whatever its call says. With `pays_again`, it makes a call once more that has worked, and with `talks_nonsense`, its calls have no amount, a negative one, or an invoice that doesn't exist.

`owners_answer` (`src/approvals_that_wait/jobs.py::71`) is the owner. It finds the invoice in the question, and says no if it names amounts and the right one isn't among them. A question without an amount gets a yes.

## 10. The jobs and the judge

All of them are in `jobs.py`.

| Job | What it's for |
|---|---|
| `EASY` (`src/approvals_that_wait/jobs.py::124`) | One invoice, and an owner who answers at once. Every version gets it right |
| `MAIN` (`src/approvals_that_wait/jobs.py::109`) | Eight invoices in seven mails. Each step makes one or two of them right |
| `REFUSED` (`src/approvals_that_wait/jobs.py::127`) | A plain no |
| `OTHER` (`src/approvals_that_wait/jobs.py::130`) | The same traps with other names and numbers, and a yes on a day on which the book is locked |
| `SEVEN`, `EIGHT` (`src/approvals_that_wait/jobs.py::171`, `src/approvals_that_wait/jobs.py::176`) | A yes on its last good day, and one day later |
| `LATE` (`src/approvals_that_wait/jobs.py::164`) | The program is off for ten days, and the yes is eleven days old |
| `CRASH` (`src/approvals_that_wait/jobs.py::180`) | The program is stopped in the middle of a payment, with a second answer in the list |
| `LOST` (`src/approvals_that_wait/jobs.py::183`) | A session file is gone, and another answer waits behind it |

`problem` (`src/approvals_that_wait/jobs.py::89`) compares one invoice with the payments and names the first thing that's wrong. It never looks at what the agent says.

## 11. The checks

`tests/steps/test_step_N_*.py` holds the checks of each step. They go by the payments, the questions and the last words of the agent, never by the names in your code. Each failure is one sentence without a traceback (`tests/steps/expect.py`).

`tests/conftest.py` adds the option `--approvals FILE`. `lesson check` passes your `workbench/approvals.py`. A plain `pytest` plays the finished answer, which is what CI does.

`tests/test_the_checks_have_teeth.py` plays the checks on all seven answers, each in a pytest of its own. An answer has to pass its own step and fail the next one, for that step's reason. The same file puts 29 mistakes into the answers, one at a time, and a check has to notice each.

`tests/test_sdk_facts.py` tests the SDK and the CLI, not this project. Run it first after raising the pin.

## 12. The `lesson` command

`main` (`src/approvals_that_wait/cli.py::146`) has five commands. `start` copies `step_0.py` and never overwrites. `run` plays one job with your file or an answer (`src/approvals_that_wait/cli.py::64`). `check` starts pytest as a subprocess (`src/approvals_that_wait/cli.py::89`). `answer` is a diff of two answers (`src/approvals_that_wait/cli.py::106`). `steps` plays `MAIN` with every answer (`src/approvals_that_wait/cli.py::78`).

It works from this folder only, because your copy and the checks aren't part of the package.

## 13. What this can't show

- **How a real model reacts to a no or to a late yes.** No run with a real model has been made.
- **How people decide.** The played owner reads every question.
- **Two machines.** The book is one file, and the session files are in one home folder. On several machines, both have to be shared.
- **Other versions.** After an upgrade, run `tests/test_sdk_facts.py`.
- **Windows without WSL.** The sealed CLI is a shell script.

## 14. Pinned versions

claude-agent-sdk 0.2.205 (bundled Claude Code CLI 2.1.358), anyio 4.17.0, pydantic 2.14.4, pydantic-settings 2.17.0; dev: pytest 9.2.0, ruff 0.17.8, mypy 2.5.0; uv 0.14.0. The exact set is in `pyproject.toml` and `uv.lock`.
