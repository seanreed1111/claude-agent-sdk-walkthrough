# tools-that-work architecture: tools made for a model, and the lab that tests them

How the finished tools guide the model and check it, how the lab plays them for free, and how the checks judge your version. Written for claude-agent-sdk 0.2.205 (Claude Code CLI 2.1.358). Code references use `path::line`.

## Contents

1. [The big picture](#1-the-big-picture)
2. [The tools](#2-the-tools)
3. [The way of a booking](#3-the-way-of-a-booking)
4. [The booking system](#4-the-booking-system)
5. [The agent](#5-the-agent)
6. [The lab](#6-the-lab)
7. [The played model](#7-the-played-model)
8. [The jobs and the judge](#8-the-jobs-and-the-judge)
9. [The checks](#9-the-checks)
10. [The `lesson` command](#10-the-lesson-command)
11. [Beyond the lesson: steps 7 and 8](#11-beyond-the-lesson-steps-7-and-8)
12. [What this can't show](#12-what-this-cant-show)
13. [Pinned versions](#13-pinned-versions)

## 1. The big picture

Everything is real except the model. The SDK starts the Claude Code CLI that ships with it. The CLI sends your tool definitions to the API and passes the calls back to your Python process, where the SDK checks them and runs your functions. Only the replies of the Claude API are scripted.

```mermaid
flowchart TB
    subgraph py [your Python process]
      AGENT["run_agent"] --> SDK[ClaudeSDKClient]
      TOOLS["rooms_server: an in-process MCP server"] --> SYS[("InMemoryRooms")]
      API["ScriptedApi on 127.0.0.1"] --> MODEL[PlayedModel]
      JUDGE["problem(): compares wishes and calendar"] --> SYS
    end
    subgraph cc [Claude Code CLI, sealed environment]
      LOOP["agent loop, permissions, size limits"]
    end
    SDK <--> LOOP
    LOOP -- "tool calls" --> TOOLS
    TOOLS -- "text, is_error" --> LOOP
    LOOP <-- "POST /v1/messages" --> API
```

| Part | File |
|---|---|
| The tools after each step | `src/tools_that_work/answers/step_0.py` to `step_6.py` |
| What no step changes | `agent.py`, `rooms.py`, `config.py` |
| The lab | `lab.py`, `scripted_api.py`, `played_model.py`, `what_was_sent.py`, `jobs.py` |
| The command line | `cli.py`, `load.py` |
| The two steps that the blog post adds | `further/` |

## 2. The tools

`rooms_server` (`src/tools_that_work/answers/step_6.py::87`) makes an MCP server for one run and one member. Its tools are functions inside it, so they use `system` and `member` without asking the model for either.

- `When` (`src/tools_that_work/answers/step_6.py::66`) holds the day and both times, and refuses an end before the start. `Clock` (`src/tools_that_work/answers/step_6.py::63`) refuses a time with a time zone.
- `Need` (`src/tools_that_work/answers/step_6.py::78`) and `NewBooking` (`src/tools_that_work/answers/step_6.py::82`) describe the inputs. Each is used twice: `model_json_schema()` is what the model sees, and `model_validate()` checks what comes back.
- `find_free_rooms` (`src/tools_that_work/answers/step_6.py::117`) compares the times in code, through `free_rooms` (`src/tools_that_work/answers/step_6.py::100`). It answers with at most `MOST` rooms (`src/tools_that_work/answers/step_6.py::16`), the smallest first, and says how many it left out. What could never be booked is refused here already (`src/tools_that_work/answers/step_6.py::90`).
- `create_booking` (`src/tools_that_work/answers/step_6.py::139`) checks the input, looks for the same booking (`is_same`, `src/tools_that_work/answers/step_6.py::107`), looks whether the room is free, and only then books.
- `ADVICE` (`src/tools_that_work/answers/step_6.py::20`) turns the codes of the booking system into sentences. `_not_valid` (`src/tools_that_work/answers/step_6.py::43`) does the same for wrong inputs, with the descriptions of the fields. `NO_ANSWER` (`src/tools_that_work/answers/step_6.py::26`) is for a call without an answer. Everything else goes into the log, and the model gets one sentence (`_broken`, `src/tools_that_work/answers/step_6.py::34`).

What is checked where, in 0.2.205:

| What | Before your function | In your function |
|---|---|---|
| Required inputs, types, `enum`, `minimum` | checked by the SDK, "Input validation error: ..." | checked again by Pydantic |
| `"format": "date"` and `"format": "time"` | not checked | `model_validate` |
| Inputs that the schema doesn't have | let through, unless it says `additionalProperties: false` | Pydantic leaves them out |
| Taken, booked already | | `create_booking` |

Limits of this design:

- `create_booking` doesn't know how many people come. A model that skips `find_free_rooms` can book a room that's too small.
- Between looking and booking, another program can take the room, or a slow first call of our own can still be booked. Only the booking system could rule that out.
- A day in the past isn't refused.
- Two bookings with the same title, day and times, by the same member, are taken for one. If somebody needs two rooms at once, the titles have to differ. And the model writes the title, so another wording is another booking.
- A wish that's booked in pieces counts as several bookings. If one piece fails, the others stay.

## 3. The way of a booking

```mermaid
sequenceDiagram
    participant M as model
    participant C as Claude Code CLI
    participant T as create_booking
    participant S as booking system
    M->>C: room, day, start, end, title
    C->>T: the call
    Note over T: the SDK checks required inputs and types
    T->>T: NewBooking.model_validate
    T->>S: bookings()
    alt the same booking is there
        T-->>M: booked already, in R-08
    else the room is taken
        T-->>M: error: taken, these are free
    else
        T->>S: book(), with the member of the program
        alt refused
            T-->>M: error: what to do instead
        else no answer
            T-->>M: error: booked or not, send the same call again
        else
            T-->>M: OK
        end
    end
```

Results over 50,000 characters are written to a file, and the model gets the path and the first 2,000 characters. Far longer results, 150,000 characters in the test, become a message that they're too long. Neither is marked as an error. `ToolCall.was_cut` (`src/tools_that_work/what_was_sent.py::24`) recognizes both.

## 4. The booking system

`RoomSystem` (`src/tools_that_work/rooms.py::59`) is the protocol that the tools use. `InMemoryRooms` (`src/tools_that_work/rooms.py::71`) is the implementation. It has four bad habits on purpose:

- It books a room that's taken.
- Its refusal, `Refused` (`src/tools_that_work/rooms.py::50`), is only a number when you turn it into a text. The reason is in `code`.
- For the titles in `loses_answer_for`, it books and then raises a `TimeoutError`, once for each.
- For those in `never_hears_of`, it raises the same error and has booked nothing.

`made` holds the agent's own bookings, apart from those that were there before.

## 5. The agent

`agent_options` (`src/tools_that_work/agent.py::29`) is the same for every step. It has no built-in tools, so the model sees your definitions in full, and nothing of yours is held back for tool search. `allowed_tools=["mcp__rooms"]` allows every tool of the server, whatever its name. The system prompt says who is signed in and nothing about how to use the tools, so that a repair has to come from them. `run_agent` (`src/tools_that_work/agent.py::51`) sends one request and returns the last answer.

## 6. The lab

`Lab` (`src/tools_that_work/lab.py::37`) gives one run an empty home, an empty working folder and a scripted API. `seal` (`src/tools_that_work/lab.py::49`) ties the options to it:

- The CLI is started by a small script with `env -i`, because `ClaudeAgentOptions.env` only adds to what your shell has exported. Your key and your settings can't get in. `play` uses the default `Settings` for the same reason.
- The run gets 100 turns and no budget. The CLI puts a price on the made-up tokens, and a budget would end a free run for money that nobody spends.

`play` (`src/tools_that_work/lab.py::118`) runs one job and returns `Played` (`src/tools_that_work/lab.py::94`): the report, the calendar and every request. With `system`, a second run goes on with the same calendar. What the model was told and what it called is read out of the requests (`what_was_sent.py`). An exception in the scripted model is raised again here. The CLI alone would end with `success` and an "API Error" text.

`load_tools` (`src/tools_that_work/load.py::26`) loads your file and the answers in the same way. It puts the module into `sys.modules`, because Pydantic looks there for the types of a model.

## 7. The played model

`PlayedModel` (`src/tools_that_work/played_model.py::52`) has no memory. `reply` (`src/tools_that_work/played_model.py::59`) goes through the wishes in order and works out the next call from the request alone:

1. **Pieces** (`src/tools_that_work/played_model.py::124`): the whole time at once, unless an error has named a number of hours. It takes the smallest one.
2. **A room**: with `find_free_rooms`, the first one that it names. Without, it goes through the rooms from the smallest and reads the bookings of each (`src/tools_that_work/played_model.py::220`).
3. **A clash** (`src/tools_that_work/played_model.py::246`): only a booking with the same start. That's the mistake that step 4 makes harmless.
4. **The day** (`src/tools_that_work/played_model.py::147`): month first, unless the definition or an error has `YYYY-MM-DD` or the format `date`.
5. **After an error** (`src/tools_that_work/played_model.py::192`): the same call if there was no answer, the right form of the day, or another room if the error names one. Otherwise it gives up. Three tries at most for each piece.

Three settings change its character. `writes_us_dates` ignores the description of a date, and learns only from an error. `skips_looking` books R-05 without asking. `adds_an_account` sends a `member` that nobody asked for. They are for the second line of defense: a check in code has to hold even if the words don't reach the model.

## 8. The jobs and the judge

All of them are in `jobs.py`.

| Job | What it's for |
|---|---|
| `EASY` (`src/tools_that_work/jobs.py::95`) | One wish, on a day that reads the same in both orders. Every version gets it right |
| `MAIN` (`src/tools_that_work/jobs.py::76`) | Seven wishes. Six have a trap, one for each step |
| `OTHER` (`src/tools_that_work/jobs.py::99`) | The same traps with other numbers, and one wish that can't be granted |
| `ALIKE` (`src/tools_that_work/jobs.py::119`) | Four interviews that differ only in the day or a time, a stranger's, and a call that never arrives. For a step 5 that is too eager |

`problem` (`src/tools_that_work/jobs.py::143`) compares one wish with the calendar and names the first thing that's wrong. It never looks at what the agent says.

## 9. The checks

`tests/steps/test_step_N_*.py` holds the checks of each step. They go by the calendar, the calls and the definitions in the request, never by the names in your code. Where a job wouldn't show a gap, `ask` (`src/tools_that_work/lab.py::151`) calls a tool directly, through the same CLI. Each failure is one sentence without a traceback (`tests/steps/expect.py`).

`tests/conftest.py` adds the option `--tools FILE`. `lesson check` passes your `workbench/tools.py`. A plain `pytest` plays the finished answer, which is what CI does.

`tests/test_the_checks_have_teeth.py` plays the checks on all seven answers, each in a pytest of its own. An answer has to pass its own step and fail the next one, for that step's reason. The same file puts 26 mistakes into the answers, one at a time, and a check has to notice each.

`tests/test_sdk_facts.py` tests the SDK and the CLI, not this project. Run it first after raising the pin.

## 10. The `lesson` command

`main` (`src/tools_that_work/cli.py::171`) has seven commands. `start` copies `step_0.py` and never overwrites. `run` plays one job with your file or an answer, and can change the model's character or play twice. `tools` prints the definitions out of the first request, with the docstring of your inputs if there is one (`src/tools_that_work/cli.py::82`). `check` starts pytest as a subprocess (`src/tools_that_work/cli.py::109`). `answer` is a diff of two answers (`src/tools_that_work/cli.py::126`). `steps` plays `MAIN` with every answer (`src/tools_that_work/cli.py::97`). `further` plays the two steps of the blog post (`src/tools_that_work/further/show.py::41`, `src/tools_that_work/further/show.py::86`).

It works from this folder only, because your copy and the checks aren't part of the package.

## 11. Beyond the lesson: steps 7 and 8

`further/` belongs to the blog post and not to the lesson.

**Step 7** (`with_many_tools`, `src/tools_that_work/further/step_7.py::11`) is for an agent with fifty tools. `building_server` (`src/tools_that_work/further/building.py::94`) makes 48 more, in two versions: with the vendor's module numbers, or with names in people's words. The options keep the two tools for rooms in every request (`alwaysLoad`) and put the others behind the built-in tool `ToolSearch`.

```mermaid
flowchart LR
    R["rooms: alwaysLoad"] -- "in full" --> M[model]
    B["building: 48 tools"] -- "names only" --> M
    M -- "ToolSearch(words)" --> S{"a word in the name<br/>or the description?"}
    S -- "yes" --> F["up to 5 tools, in full"]
    S -- "no" --> N["No matching deferred tools found"]
    F --> M
    N --> M
```

The search belongs to Claude Code. It compares words, and nothing in it is scripted here. So `find_tools` (`src/tools_that_work/further/lab.py::201`) can tell without a real model whether your tools are found.

**Step 8** (`src/tools_that_work/further/step_8.py::118`) is step 6 for a booking system that is slow:

- `find_free_rooms` is marked with `ONLY_READS`, so Claude Code sends several calls at once. `in_a_thread` inside `rooms_server` keeps the blocking client from holding up the event loop, which would undo that.
- Each question to the system has a limit, `PATIENCE`. When it's over, `TooSlow` becomes a sentence that says that this call has changed nothing. While a booking of the same wish is on its way, `create_booking` says that instead (`is_sent`).
- `book_once` sends a booking once. `asyncio.wait` stops waiting without cancelling the request, and a second call for the same wish waits for the first request. So a late answer doesn't lead to a second booking. This holds within one run. Across two runs, only a key that the booking system accepts once would help.
- `with_a_last_limit` (`src/tools_that_work/further/step_8.py::111`) sets Claude Code's own limit, for a tool that has none. It can't end a function that blocks.

A thread can't be stopped. After the limit, the question goes on in the background, and its answer is thrown away. So give the client a limit of its own for questions, too.

`SlowRooms` (`src/tools_that_work/further/slow_rooms.py::13`) plays the system. A booking that it was sent arrives even if the call is cancelled, as with a real one. `VisitModel` (`src/tools_that_work/further/lab.py::76`) plays the model for step 7. It knows that a garage is for parking, as a real model does, and it searches only once, which a real model may not.

## 12. What this can't show

- **How often a real model makes these mistakes.** No run with a real model has been made.
- **Which wording a real model understands best.** The played one looks for certain words.
- **Other versions.** After an upgrade, run `tests/test_sdk_facts.py`.
- **Windows without WSL.** The sealed CLI is a shell script.

## 13. Pinned versions

claude-agent-sdk 0.2.205 (bundled Claude Code CLI 2.1.358), anyio 4.17.0, pydantic 2.14.4, pydantic-settings 2.17.0; dev: pytest 9.2.0, ruff 0.17.8, mypy 2.5.0; uv 0.14.0. The exact set is in `pyproject.toml` and `uv.lock`.
