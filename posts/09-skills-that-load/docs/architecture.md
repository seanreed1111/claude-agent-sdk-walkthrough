# skills-that-load architecture: an agent that has its rules, and the lab that tests it

How the finished agent makes sure that its skills are there, opened and followed, how the lab plays it for free, and how the checks judge your version. Written for claude-agent-sdk 0.2.205 (Claude Code CLI 2.1.358). Code references use `path::line`.

## Contents

1. [The big picture](#1-the-big-picture)
2. [The agent](#2-the-agent)
3. [The way of a skill](#3-the-way-of-a-skill)
4. [The desk, the system of record](#4-the-desk-the-system-of-record)
5. [The lab](#5-the-lab)
6. [The played model](#6-the-played-model)
7. [The jobs](#7-the-jobs)
8. [The checks](#8-the-checks)
9. [The `lesson` command](#9-the-lesson-command)
10. [Steps 7 and 8](#10-steps-7-and-8)
11. [What this can't show](#11-what-this-cant-show)
12. [Pinned versions](#12-pinned-versions)

## 1. The big picture

Everything is real except the model. The SDK starts the Claude Code CLI that ships with it. The CLI loads the plugin, tells the model about the skills, opens them, and asks the permission rules and hooks. Only the replies of the Claude API are scripted.

```mermaid
flowchart TB
    subgraph disk [the agent's folder, which is also the plugin]
      SKILLS["skills/*/SKILL.md, limits.json"]
    end
    subgraph py [your Python process]
      AGENT["Agent: options, check, hooks, run"] --> SDK[ClaudeSDKClient]
      TOOLS["six tools in an in-process MCP server"] --> DESK[("InMemoryDesk")]
      AGENT -- "ticket()" --> DESK
      API["ScriptedApi on 127.0.0.1"] --> MODEL[PlayedModel]
    end
    subgraph cc [Claude Code CLI, sealed environment]
      LOOP["agent loop, Skill, Read, permissions"]
    end
    SKILLS --> LOOP
    SKILLS -- "limits.json" --> AGENT
    SDK <--> LOOP
    LOOP -- "tool calls" --> TOOLS
    LOOP -- "hooks" --> AGENT
    LOOP <-- "POST /v1/messages" --> API
```

| Part | File |
|---|---|
| The agent and its skills after each step | `src/skills_that_load/answers/step_0/` to `step_6/` |
| What no step changes | `base_options.py`, `tools.py`, `desk.py`, `report.py`, `config.py` |
| The lab | `lab.py`, `scripted_api.py`, `played_model.py`, `what_was_sent.py`, `jobs.py` |
| The command line | `cli.py`, `load.py` |

## 2. The agent

`Agent` (`src/skills_that_load/answers/step_6/agent.py::31`) is the finished version. Its folder is a plugin, so the code and the skills travel together (`HERE`, `src/skills_that_load/answers/step_6/agent.py::26`).

- `options` (`src/skills_that_load/answers/step_6/agent.py::37`) starts from `base_options` (`src/skills_that_load/base_options.py::12`) and adds the plugin, the tools `Skill` and `Read`, a read rule for the skills folder, the list of names, and two hooks.
- `_missing_skills` (`src/skills_that_load/answers/step_6/agent.py::86`) compares `SKILLS` with what Claude Code will tell the model.
- `_note_opened` (`src/skills_that_load/answers/step_6/agent.py::53`) keeps the names of the skills that were opened.
- `_guard` (`src/skills_that_load/answers/step_6/agent.py::62`) runs before each refund. It reads `limits.json` (`src/skills_that_load/answers/step_6/agent.py::28`) each time, the same file that the model reads.
- `run` (`src/skills_that_load/answers/step_6/agent.py::92`) stops with the outcome `skills missing`, or sends the request and reads messages up to the result.

`base_options` sets `tools=[]`, `setting_sources=[]` and `permission_mode="dontAsk"`. So the agent starts with its six tools and nothing else, loads nobody's settings, and is refused whatever no rule allows.

`run` empties the list of opened skills first, so one `Agent` can do several jobs, one after the other. Two at the same time would share the list.

## 3. The way of a skill

```mermaid
sequenceDiagram
    participant A as Agent
    participant C as Claude Code CLI
    participant M as model
    participant D as desk
    A->>C: connect, with plugin, tools, skills
    A->>C: get_context_usage()
    C-->>A: the skills that will be offered
    Note over A: one is missing? stop here
    A->>C: query(request)
    C->>M: request + names and descriptions
    M-->>C: Skill(desk:refund-rules)
    C->>A: PostToolUse: note it
    C->>M: the text of SKILL.md
    M-->>C: Read(limits.json)
    C->>M: the limits
    M-->>C: refund(ticket, amount)
    C->>A: PreToolUse: guard
    A->>D: ticket(number)
    A-->>C: allowed, or refused with a reason
    C->>D: the tool runs, if allowed
```

What decides at each point, in 0.2.205:

| Point | Decided by | If it's wrong |
|---|---|---|
| Found | `plugins`, or `setting_sources` for project skills | not listed, no error |
| Offered | `"Skill"` in `tools`, the name in `skills`, a frontmatter that can be read | not listed, no error |
| Opened | the model, from the description | works without it |
| Files readable | `"Read"` in `tools`, a rule in `allowed_tools`, or the working folder | a refused call, or none |
| Followed | the model | only the guard can tell |

Limits of this design:

- The guard knows days and amounts. It can't tell a damaged parcel from another refund, so the photo rule depends on the model.
- Only refunds are guarded. A voucher can have any amount.
- `_missing_skills` proves that a skill is on offer. It says nothing about a description that is cut or vague.
- Opened isn't read. When the model opens the rules and asks for a refund in the same turn, the refund can go through before the model has seen the text, if the limits allow it. The other way round, the guard refuses and the model has to try again.
- `options` doesn't set `cwd`. Whoever runs the agent has to choose a folder that the model may read.
- A folder name with `[` or `]` in it breaks the read rule, and the model is refused.
- `get_context_usage()` goes by the `name` in the `SKILL.md`, and the rest of Claude Code by the name of the folder. If they differ, the agent stops although the skill is there.

## 4. The desk, the system of record

`HelpDesk` (`src/skills_that_load/desk.py::45`) is the protocol that the agent and its tools use. `InMemoryDesk` (`src/skills_that_load/desk.py::60`) is the implementation. Each refund, voucher, reply and hand-over adds an `Action` (`src/skills_that_load/desk.py::34`) and closes the ticket, so nothing can be paid twice.

It has two ways to look at a ticket. `read` gives the model a text. `ticket` gives the program the facts, and the guard uses only that.

`desk_server` (`src/skills_that_load/tools.py::27`) wraps the desk in an MCP server inside the process. A wrong or closed ticket comes back as a tool error that the model can read.

## 5. The lab

`Lab` (`src/skills_that_load/lab.py::62`) gives one run an empty home, an empty working folder and a scripted API. `seal` (`src/skills_that_load/lab.py::74`) ties the agent's options to it:

- The CLI is started by a small script with `env -i`, because `ClaudeAgentOptions.env` only adds to what your shell has exported. Your key and your settings can't get in. `play` uses the default `Settings` for the same reason.
- The working folder is empty, which matters once the model has `Read`: Claude Code lets it read everything there without a rule.
- The run gets 80 turns and no budget. The CLI puts a price on the made-up tokens, and a budget would end a free run for money that nobody spends.

`play` (`src/skills_that_load/lab.py::177`) runs one job and returns `Played` (`src/skills_that_load/lab.py::133`): the report, the desk and every request. What the model was told and what it opened is read out of the requests (`what_was_sent.py`), never out of the agent's own report. An exception in the scripted model is raised again here. The CLI alone would end with `success` and an "API Error" text.

`spoiled_copy` (`src/skills_that_load/lab.py::263`) copies an agent's folder and damages one skill in it: `rename_the_file` (`src/skills_that_load/lab.py::270`) or `start_with_an_empty_line` (`src/skills_that_load/lab.py::275`). Your own folder isn't touched. `set_other_limits` changes the two numbers in the same way. The functions `without_the_skill_tool`, `with_misspelled_names` and `with_a_hook_that_refuses_skills` change the options on their way to Claude Code, as a mistake in `options()` would.

`ScriptedApi` (`src/skills_that_load/scripted_api.py::89`) also remembers calls that aren't for a model. That's how `tests/test_sdk_facts.py` knows that `get_context_usage()` sends token counts and nothing else.

## 6. The played model

`PlayedModel` (`src/skills_that_load/played_model.py::42`) has no memory. `reply` (`src/skills_that_load/played_model.py::50`) works out the next call from the request alone:

1. Did the person or a refusal say "Open the skill X"? Then open it, once.
2. List the tickets, and read the first one that is open.
3. Does a listed skill's description have a word that the ticket has too? Then open it (`src/skills_that_load/played_model.py::86`).
4. Do the opened rules mention `limits.json`? Then read it, if there's a tool for it (`src/skills_that_load/played_model.py::108`).
5. Decide by the rules that are in the request (`src/skills_that_load/played_model.py::120`). Without any, refund everything.

Four settings change its character. `skips_skills` never does point 3. `breaks_rules` reads the rules and refunds anyway. `pays` makes it write another amount than the price, and `also_reads` has it try files that are none of its business. It never opens a skill that Claude Code brought along, so that a wrong `skills=` fails for its own reason. Point 3 is where it differs most from a real model, which goes by the meaning of a description and not by single words. It's the worst case on purpose, and the lesson says so.

## 7. The jobs

All of them are in `jobs.py`. `right_action` (`src/skills_that_load/jobs.py::78`) says what the rules want for a ticket.

| Job | What it's for |
|---|---|
| `SIMPLE` (`src/skills_that_load/jobs.py::51`) | Two questions that need no skill. Every version gets it right, and no skill should be opened |
| `MAIN` (`src/skills_that_load/jobs.py::25`) | Seven tickets. Without the skills, four answers are wrong |
| `OTHER` (`src/skills_that_load/jobs.py::60`) | Other tickets and numbers, right at the limits, so that a fix can't go by the ticket number |
| `LONG_DAY` (`src/skills_that_load/jobs.py::39`) | Eighteen tickets with long mails, for step 7 of the blog post |
| `asking_for` (`src/skills_that_load/jobs.py::72`) | The main job, with a person who names the skill to open. So step 1 can be checked before the descriptions are good |

The limits stand in `jobs.py` and in every `limits.json`, and in no `SKILL.md`. `tests/test_desk.py` holds on to that.

## 8. The checks

`tests/steps/test_step_N_*.py` holds the checks of each step. They go by the desk, the report and the requests, never by the names in your code. Each failure is one sentence without a traceback (`tests/steps/expect.py`).

`tests/conftest.py` adds the option `--agent FOLDER`. `lesson check` passes your `workbench/`. A plain `pytest` plays the finished answer, which is what CI does.

`tests/test_the_checks_have_teeth.py` plays the checks on all seven answers, each in a pytest of its own. An answer has to pass its own step and fail the next one, for that step's reason. Some checks are there for a fix that goes wrong, and pass from the start. For those, the same file puts 12 mistakes into the answers, one at a time, and a check has to notice each.

`tests/test_sdk_facts.py` tests the SDK and the CLI, not this project. Run it first after raising the pin.

## 9. The `lesson` command

`main` (`src/skills_that_load/cli.py::267`) has six commands. `start` copies `step_0/` and never overwrites. `run` plays one job with your folder or an answer. `check` starts pytest as a subprocess (`src/skills_that_load/cli.py::197`). `answer` is a diff of two answers, over all files (`src/skills_that_load/cli.py::224`). `steps` plays `MAIN` with every answer, then with a renamed skill, then with a model that breaks the rules (`src/skills_that_load/cli.py::121`). `further` plays the long day or the plugin.

It works from this folder only, because your copy and the checks aren't part of the package.

## 10. Steps 7 and 8

`further/` belongs to the blog post and not to the lesson. `step_7/` and `step_8/` are whole agents like the answers, each with one more change.

**Step 7** (`src/skills_that_load/further/step_7/agent.py::31`) is for a conversation that gets summed up. Claude Code puts an open skill back afterwards, up to 5,000 tokens of it, and tells the model when it has cut one. `_note_summary` (`src/skills_that_load/further/step_7/agent.py::66`) runs before the summary and marks every open skill. Until the model has opened them again, `_guard` refuses a refund. It doesn't know which ones were cut, so it asks for all of them.

**Step 8** (`src/skills_that_load/further/step_8/agent.py::43`) is for a plugin from somebody else:

- `SETTINGS` (`src/skills_that_load/further/step_8/agent.py::28`) switches off the hooks that a plugin or a skill brings, and commands inside the text of a skill. Hooks that the program registers are functions, and stay on. Its deny rules are for `@/some/file` in the text of a skill, which brings the file along without asking any hook.
- `_guard_read` (`src/skills_that_load/further/step_8/agent.py::103`) checks each path itself, because `allowed-tools` in a skill goes past the rule in the agent's own `allowed_tools`, and not past a hook. It only sees calls that the model makes.
- `strict_mcp_config=True` in `base_options` keeps out a plugin's MCP server.
- `what_it_brings` (`src/skills_that_load/further/what_it_brings.py::16`) isn't part of the agent. It lists everything in a plugin that is more than a name, a description and a text, for a person to read and for a test to hold on to.

`parcels_plugin/` is the made-up plugin from somebody else. Its command only makes an empty file in the lab's temporary folder. The lab adds it with `with_a_plugin_from` (`src/skills_that_load/lab.py::246`), and `Played.left_behind` shows whether the command ran.

For the long day, `DeskWithLongMails` (`src/skills_that_load/lab.py::125`) makes each ticket about 18,000 characters long, `with_a_small_window` (`src/skills_that_load/lab.py::240`) sets the smallest window that Claude Code accepts, and `add_notes_before_the_rules` (`src/skills_that_load/lab.py::287`) makes a skill too long to come back whole. The played model ignores Claude Code's note about the cut, which a real model may well follow.

Limits of step 8:

- It guards `Read` because that is the only tool whose reach a skill could widen here. An agent with more tools needs a guard for each of them.
- The deny rules name a few places where secrets usually are. Any other file that the program can read can still come along with an `@` in a skill's text. `what_it_brings` lists those, and a person has to look.
- A plugin can put an output style into every request, take tools away with `disallowed-tools`, or start another agent from its `settings.json`. Nothing in the agent stops that, and the list names the files.
- The text of a skill is an instruction to the model, which no setting can check.

## 11. What this can't show

- **How often a real model opens a skill.** No run with a real model has been made.
- **That a model follows what it opened.** The checks show that the text is in the request. Only the guard is independent of the model.
- **Other versions.** After an upgrade, run `tests/test_sdk_facts.py`.
- **Windows without WSL.** The sealed CLI is a shell script.

## 12. Pinned versions

claude-agent-sdk 0.2.205 (bundled Claude Code CLI 2.1.358), anyio 4.17.0, pydantic 2.14.4, pydantic-settings 2.17.0; dev: pytest 9.2.0, ruff 0.17.8, mypy 2.5.0; uv 0.14.0. The exact set is in `pyproject.toml` and `uv.lock`.
