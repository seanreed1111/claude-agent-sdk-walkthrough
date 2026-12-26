# dep-doctor fix architecture

How the fixing agent is put together: what runs where, what checks each edit, and who decides whether the result stays. Code references use `path::line`. The `audit` and `chat` commands are unchanged from post 1 and are described in [its architecture document](../../01-audit-agent/docs/architecture.md).

## Contents

1. [The big picture](#1-the-big-picture)
2. [From report to plan](#2-from-report-to-plan)
3. [The agent options](#3-the-agent-options)
4. [How one edit is approved](#4-how-one-edit-is-approved)
5. [The two checks and their environment](#5-the-two-checks-and-their-environment)
6. [What the agent is told, and in which role](#6-what-the-agent-is-told-and-in-which-role)
7. [The test gate and the Stop hook](#7-the-test-gate-and-the-stop-hook)
8. [The verdict and the rollback](#8-the-verdict-and-the-rollback)
9. [What this does not protect against](#9-what-this-does-not-protect-against)
10. [Testing seams](#10-testing-seams)
11. [Pinned versions](#11-pinned-versions)

## 1. The big picture

Two agents, two sets of rights. The auditor reads and never writes. The fixer writes, but only what a plan built by ordinary code allows. They meet in a JSON file.

```mermaid
flowchart TB
    subgraph py [Python process: dep-doctor fix]
      PLAN[make_plan] --> OPT[build_fix_options]
      OPT --> FIX[fixer.fix]
      POL[fix_policy] --> PRE[PreToolUse hook]
      POL --> CB[can_use_tool]
      POST[PostToolUse hook]
      STOP[Stop hook] --> GATE[Gate]
      FIX --> GATE
      MCP[in-process MCP server 'checks'] --> LOG[CheckLog]
      GATE --> LOG
      POST --> LOG
    end
    subgraph cc [Claude Code CLI subprocess]
      LOOP[agent loop] --> TOOLS[Read / Glob / Edit]
      CK[(file checkpoints)]
    end
    subgraph uv [uv subprocesses, clean environment]
      RES[uv pip compile]
      TEST[pytest on a copy]
    end
    REPORT[(report.json)] --> PLAN
    PYPI[(pypi.org)] --> PLAN
    FIX <--> LOOP
    LOOP <--> MODEL[(Claude model)]
    LOOP --> PRE & CB & POST & STOP
    LOOP <--> MCP
    POST --> RES
    GATE --> TEST
    FIX -- rewind_files --> CK
```

## 2. From report to plan

- `run_fix` (`src/dep_doctor/cli.py::168`) loads the report, builds the plan, prints it, and stops there with `--dry-run`. Without `--trust-project-code` it refuses to go further.
- `read_pins` (`src/dep_doctor/pins.py::57`) reads the exact `==` pins from the project itself.
- `make_plan` (`src/dep_doctor/plan.py::60`) treats the report as unverified. A finding must match a real pin and its version. A package pinned in more than one place is left to a person. The highest allowed version, the ceiling, comes from PyPI and not from the report. Free text, such as `recommendation`, is dropped, and advisory ids must have an exact GHSA, CVE or PYSEC shape, so nothing a model wrote in prose reaches the agent that can edit.
- `Upgrade.allows` (`plan.py::38`) accepts the original version or a final release above it, up to the ceiling.

## 3. The agent options

`build_fix_options` (`src/dep_doctor/fix_options.py::32`):

| Option | Value | Why |
|---|---|---|
| `tools` | `Read`, `Glob`, `Edit` | No Bash and no Write, so every change goes through `Edit` |
| `allowed_tools` | not set | Listing a tool approves its calls before `can_use_tool` is asked |
| `permission_mode` | `"default"` | Each edit needs a yes from the callback; `acceptEdits` would skip it |
| `hooks` | `PreToolUse`, `PostToolUse`, `Stop` (`fix_options.py::60`) | Prevent, inform, hold |
| `mcp_servers` | `checks`, in-process | Lets the agent read check output as data |
| `enable_file_checkpointing`, `extra_args` | on, `replay-user-messages` (`fix_options.py::68`) | Backups, and the message id to rewind to |
| `output_format` | not set | A structured answer can end the run over the Stop hook's objection |
| `verbatim_prompts`, `env` | on, `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` (`fix_options.py::71`) | The prompt is sent as written, and notes Claude Code keeps on the user's machine stay out |
| `max_turns`, `max_budget_usd` | from `Settings` | The run ends at the turn limit, or once its cost has passed the budget |

## 4. How one edit is approved

`fix_policy` (`src/dep_doctor/fix_policy.py::21`) is one pure function. The `PreToolUse` hook and `can_use_tool` both call it, through `make_policy_hook` and `make_policy_callback` (`src/dep_doctor/permissions.py::81`).

```mermaid
flowchart LR
    E[Edit call] --> F{file is this project's pyproject.toml?}
    F -- no --> X[denied, reason sent to the model]
    F -- yes --> SIM[apply the edit in memory]
    SIM --> D{only planned pins moved, within range?}
    D -- no --> X
    D -- yes --> RB{rebuilding the file from those moves gives the same text?}
    RB -- no --> X
    RB -- yes --> OK[allowed]
```

- `edit_policy` (`fix_policy.py::32`) works out the text after the edit.
- `unplanned_change` (`fix_policy.py::48`) compares before and after. Its last step rebuilds the file from the approved version changes alone. If the result differs from the edited text in any way, even a comment, the edit is denied.
- Every other tool goes to post 1's `path_policy`, so `.env` files and paths outside the project stay unreadable.

## 5. The two checks and their environment

`UvChecks` (`src/dep_doctor/checks.py::99`) implements the `ProjectChecks` protocol.

- Both use the Python that runs `dep-doctor`.
- `resolve` (`checks.py::118`) runs `uv pip compile --no-build`. It runs none of the project's code.
- `run_tests` (`checks.py::124`) copies the project to a temp folder, without `.git`, `.venv`, caches or `.env` files, and runs its pytest suite there with `uv run`.
- `env` (`checks.py::107`) builds the environment from nothing: a short `PATH`, a temporary `HOME` and uv cache, and whatever `DEP_DOCTOR_FIX_CHECK_ENV` adds. The API key is never in it.
- `SubprocessRunner` (`checks.py::61`) starts each command in its own process group and stops the whole group at the end, on success, timeout or cancel. A child that starts a session of its own escapes that.

## 6. What the agent is told, and in which role

A hook's `reason` reaches the model as guidance and not as tool data. With the default model it's a `system` message; other models can get it as a system reminder inside a user message. Test output can quote anything, including text written to steer an AI. So the hooks' reasons hold only fixed text (`src/dep_doctor/fix_hooks.py::22`), and the raw output waits in a `CheckLog` until the agent calls `mcp__checks__last_output` (`src/dep_doctor/tools.py::72`). There it arrives as an ordinary tool result.

## 7. The test gate and the Stop hook

- `Gate.check` (`src/dep_doctor/gate.py::28`) runs the tests for the current file and remembers the answer by the file's SHA-256, so the same file is never tested twice. A check that crashes counts as failing, and so does one during which the file changed.
- `make_test_hook` (`fix_hooks.py::56`) asks the gate each time the agent wants to stop, and sends it back at most `DEP_DOCTOR_FIX_MAX_RETRIES` times. Claude Code has its own limit on Stop hooks, but the count starts over whenever the agent calls a tool.
- The hook's timeout is longer than the check's. A Stop hook that times out lets the agent stop.

```mermaid
sequenceDiagram
    participant M as Claude model
    participant CLI as Claude Code CLI
    participant H as Stop hook
    participant G as Gate
    participant F as fixer.fix
    F->>G: check() before anything changes
    M->>CLI: "All done"
    CLI->>H: Stop
    H->>G: check()
    G-->>H: tests fail
    H-->>CLI: decision: block
    CLI->>M: system message: not finished, retry 1 of 3
    M->>CLI: last_output, then Edit
    M->>CLI: "Done"
    CLI->>H: Stop
    H->>G: check()
    G-->>H: tests pass
    CLI-->>F: ResultMessage
    F->>G: check(), answered from memory
    F->>F: keep, or rewind
```

## 8. The verdict and the rollback

`fix` (`src/dep_doctor/fixer.py::65`) decides after the agent is done. Changes stay only if the run ended without an error, the whole file still matches the plan (`_verdict`, `fixer.py::144`), and the gate passes for the exact bytes on disk.

Otherwise `_rewind` (`fixer.py::161`) calls `ClaudeSDKClient.rewind_files()` with the id of the first user message, which `_run_agent` (`fixer.py::120`) keeps. Then `fix` compares the file with the copy it took at the start and writes that copy back if they differ. A lost connection, Ctrl-C or any other exception skips the rewind and goes straight to the copy. `_treat_like_ctrl_c` (`cli.py::150`) gives `kill` and a closed terminal the same treatment.

## 9. What this does not protect against

- **The project's own code.** Running its tests runs its code and its dependencies' code as you, with network access. The copy and the clean environment limit accidents, not attacks: a symlink or an absolute path still leads out of the copy. Use a container for code you don't trust.
- **Weak tests.** The gate knows only what the tests check.
- **A bad release within the plan.** The policy allows any final release up to the latest on PyPI. It can't tell a compromised release from a good one.
- **`kill -9` or a power cut.** Nothing runs then, so an edit can stay behind. Commit first.
- **Someone else editing the file during a run.** A rollback restores the file as it was at the start.
- **Flaky tests.** One result per version of the file is all the gate asks for.

## 10. Testing seams

| Seam | Real | In the offline tests |
|---|---|---|
| Claude API | `api.anthropic.com` | `ScriptedApi` (`tests/scripted_api.py::61`), on localhost through `ANTHROPIC_BASE_URL` |
| Claude Code CLI, hooks, permissions, checkpoints | bundled with the SDK | the same, really started |
| Resolver and tests | `UvChecks` | `FakeChecks`, a function of the file's text |
| Package index | `PyPIIndex` | `FakeIndex` |
| Dying connections, failing rewinds | `ClaudeSDKClient` | `FakeFixClient` (`tests/unit/test_fixer.py::57`) |

`tests/network` runs the whole fix with the real `UvChecks` and a scripted model. `tests/live` runs it with the real model. Both are opt-in.

## 11. Pinned versions

claude-agent-sdk 0.2.200 (bundled Claude Code CLI 2.1.353), packaging 26.4, mcp 2.4.0, httpx2 2.18.1, pydantic 2.14.4, pydantic-settings 2.16.4, anyio 4.16.0; dev: pytest 9.2.0, ruff 0.17.8, mypy 2.5.0, jsonschema 4.26.0; uv 0.14.0. The exact set is in `pyproject.toml` and `uv.lock`.
