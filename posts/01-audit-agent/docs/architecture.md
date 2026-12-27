# dep-doctor architecture

How the finished agent (part 5, this folder) is put together: what runs where, how a tool call is approved, and where each Claude Agent SDK feature lives in the code. Code references use `path::line`.

## Contents

1. [The big picture](#1-the-big-picture)
2. [Startup: one settings object, one key provider](#2-startup-one-settings-object-one-key-provider)
3. [The agent options](#3-the-agent-options)
4. [The agent loop and the message stream](#4-the-agent-loop-and-the-message-stream)
5. [How a tool call is approved](#5-how-a-tool-call-is-approved)
6. [The two MCP servers](#6-the-two-mcp-servers)
7. [Validation at both edges](#7-validation-at-both-edges)
8. [Testing seams](#8-testing-seams)
9. [Pinned versions](#9-pinned-versions)

## 1. The big picture

`dep-doctor` is a thin Python program around the Claude Agent SDK. The SDK starts the bundled Claude Code CLI as a subprocess; the CLI runs the agent loop with the model, calls tools, and streams every message back to Python.

```mermaid
flowchart TB
    subgraph py [Python process: dep-doctor]
      CLI[cli.main] --> SET[Settings]
      CLI --> OPT[build_options]
      SET --> OPT
      KEY[ApiKeyProvider] --> OPT
      OPT --> RUN[AgentRunner / ClaudeSDKClient]
      RUN --> REN[render_message]
      RUN --> REP[parse_report -> AuditReport]
      DEPS[in-process MCP server 'deps'] --> IDX[PyPIIndex]
      HOOK[PreToolUse hook]
      CB[can_use_tool]
    end
    subgraph cc [Claude Code CLI subprocess]
      LOOP[agent loop]
      RG[Read / Glob]
    end
    subgraph osv [osv-mcp subprocess or HTTP server]
      SRV[query_vulnerabilities] --> DB[OsvDB]
    end
    RUN <--> LOOP
    LOOP <--> MODEL[(Claude model)]
    LOOP --> HOOK
    LOOP --> CB
    LOOP --> RG
    LOOP <--> DEPS
    LOOP <--> SRV
    IDX --> PYPI[(pypi.org)]
    DB --> OSVAPI[(api.osv.dev)]
```

## 2. Startup: one settings object, one key provider

- `Settings` (`src/dep_doctor/config.py::15`) is the only place configuration is read: `DEP_DOCTOR_*` env vars, `ANTHROPIC_API_KEY`, and an optional `.env` in the folder you run from.
- `cli.main` builds it exactly once (`src/dep_doctor/cli.py::128`) and passes it down. Nothing else reads the environment: ruff's banned-api rule (`pyproject.toml::47`) and `tests/unit/test_no_env_access.py` enforce it.
- `ApiKeyProvider` (`src/dep_doctor/keys.py::16`) is the one way the key gets in. The default reads `Settings`; `StaticKeyProvider` takes a key you fetched elsewhere.
- The key reaches the CLI subprocess through `ClaudeAgentOptions.env` (`src/dep_doctor/options.py::43`), never by writing the process environment. With no key, the CLI falls back to its own `claude login`.

## 3. The agent options

`build_options` (`src/dep_doctor/options.py::33`) is the whole agent definition:

| Option | Value | Why |
|---|---|---|
| `cwd` | the audited project | Read and Glob work relative to it |
| `tools` | `["Read", "Glob"]` | The only built-in tools that exist for this agent; no Grep, Bash or Write |
| `allowed_tools` | the two MCP tools by name (`options.py::67`) | MCP tools need an allow entry; Read and Glob deliberately get none |
| `permission_mode` | `"default"` | Calls that need approval go to `can_use_tool` |
| `hooks` | `PreToolUse` on `Read\|Glob` (`options.py::69`) | Runs for every call |
| `can_use_tool` | `make_can_use_tool` (`options.py::70`) | Same policy for calls that still need approval |
| `mcp_servers` | `deps` (in-process) and `osv` (stdio or HTTP) (`options.py::60`) | Custom and external tools |
| `output_format` | JSON schema of `AuditReport` (`options.py::73`) | The final answer is data, not prose |
| `verbatim_prompts` | `True` | Prompts are sent as written. By default the CLI expands `@path`, so a follow-up mentioning `@.env` would get past the permission gate |
| `setting_sources=[]`, `strict_mcp_config=True` | | The reader's own `~/.claude` settings can't change the agent |
| `env` | `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` | Auto memory loads even with `setting_sources=[]` |
| `model`, `max_turns`, `max_budget_usd` | from `Settings` | Every run has a turn limit, and ends once its cost has passed the budget |

`dep-doctor audit PATH --print-options` prints this summary without calling Claude.

## 4. The agent loop and the message stream

- `AgentRunner` (`src/dep_doctor/runner.py::15`) is a Protocol over `query()`; `SdkRunner` (`runner.py::24`) is the real one.
- `audit_once` (`src/dep_doctor/agent.py::25`) streams every message to `render_message` and keeps the final `ResultMessage`. `query()` yields an error result and then raises `ResultError`; both become `AuditFailed` (`agent.py::35`).
- `render_message` (`src/dep_doctor/render.py::36`) prints the init message (model, tool count, MCP server statuses), assistant text, tool calls, tool results and the result line with cost and session id. `ToolSearch` and `StructuredOutput` calls are labelled as the agent's own.
- `dep-doctor chat` uses `ClaudeSDKClient` instead (`src/dep_doctor/chat.py::43`): the session stays open, so a follow-up sees the whole audit. Chat drops `output_format` so it can answer in prose (`cli.py::122`).

```mermaid
sequenceDiagram
    participant Py as dep-doctor
    participant CLI as Claude Code CLI
    participant M as Claude model
    Py->>CLI: query(prompt, options)
    CLI-->>Py: SystemMessage(init)
    loop until done
        CLI->>M: conversation so far
        M-->>CLI: text and tool calls
        CLI-->>Py: AssistantMessage
        CLI->>CLI: approve and run tools
        CLI-->>Py: UserMessage(tool results)
    end
    M-->>CLI: StructuredOutput(report)
    CLI-->>Py: ResultMessage(structured_output, cost)
```

## 5. How a tool call is approved

The SDK checks in this order: hooks, deny rules, ask rules, permission mode, allow rules (including reads inside `cwd`, which Read approves on its own), then `can_use_tool`. That order is why this agent needs both a hook and a callback.

```mermaid
flowchart LR
    C[tool call] --> H{PreToolUse hook}
    H -- deny --> X[denied, reason sent to model]
    H -- no opinion --> R{rules and mode}
    R -- allowed: MCP tools by name, reads inside cwd --> RUN[tool runs]
    R -- needs approval --> CB{can_use_tool}
    CB -- allow --> RUN
    CB -- deny --> X
```

- `path_policy` (`src/dep_doctor/permissions.py::56`) is one pure function: Read and Glob only, inside the project only (symlinks resolved; `~` and spaces around a path refused, because the CLI would expand and trim them later), never `.env`, `.env.*` or `*.env`, also not through a symlink with another name; unknown tools are denied. `ToolSearch` and `StructuredOutput` (`permissions.py::32`) pass, because they read no files.
- The hook (`permissions.py::84`) is what stops a Read of `.env` inside the project, because that read is auto-approved before `can_use_tool` would ever be asked. `on_failure="block"` blocks the call if the hook itself crashes.
- The callback (`permissions.py::107`) covers calls that still need approval, such as reads outside `cwd`.

## 6. The two MCP servers

- **deps, in-process.** `make_deps_server` (`src/dep_doctor/tools.py::39`) wraps an async function with `@tool` (`tools.py::42`) and serves it with `create_sdk_mcp_server` (`tools.py::65`). It runs inside the Python process, closes over a `PackageIndex` (`src/dep_doctor/pypi.py::26`), and returns failures as results with `is_error`.
- **osv, external.** `build_server` (`src/osv_mcp/server.py::21`) uses the official `mcp` package's `MCPServer`. `osv_server_config` (`src/dep_doctor/tools.py::68`) tells the CLI to start it with this Python interpreter over stdio, or to connect over streamable HTTP when `DEP_DOCTOR_OSV_USES_HTTP=true`. The server runs with `server.run()` or `server.run("streamable-http", ...)` (`src/osv_mcp/__main__.py::21`).
- Tool names are `mcp__<server key>__<tool>`; the key is the `mcp_servers` dict key. Both tools are allowed by exact name rather than `mcp__osv__*`.

## 7. Validation at both edges

- **Tool inputs.** `PackageQuery` (`src/dep_doctor/models.py::15`) defines the package-name rule; its JSON schema is what `@tool` receives (pass the dict from `model_json_schema()`, never the class). The SDK validates arguments against it before the handler runs, and the handler validates again for typed access. The OSV server puts the same rules in `Annotated[str, Field(...)]` parameters (`src/osv_mcp/server.py::27`), which `MCPServer` turns into its schema.
- **Final output.** `AuditReport` (`src/dep_doctor/models.py::34`) becomes `output_format`. The CLI validates `ResultMessage.structured_output` with `parse_report` (`src/dep_doctor/agent.py::45`); `error_max_structured_output_retries`, a missing report or a report that fails validation all become `AuditFailed`.

## 8. Testing seams

| Seam | Real | Fake in tests |
|---|---|---|
| Agent loop | `SdkRunner` over `query()` | `FakeRunner` yields scripted SDK messages |
| Conversation | `ClaudeSDKClient` | `FakeChatClient` |
| API key | `SettingsKeyProvider` | `StaticKeyProvider(SecretStr("...FAKEFAKEFAKE"))` |
| PyPI | `PyPIIndex` over httpx2 | `FakeIndex`, or `httpx2.MockTransport` |
| OSV | `OsvDB` over httpx2 | `FakeVulnDB`, or `httpx2.MockTransport` |
| MCP servers | the CLI connects to them | a real `mcp.Client`, in-process or over stdio and HTTP |

The SDK's own `Transport` class is not faked: its docstring marks it internal and subject to change. Live tests (`tests/live/`) run the real agent only with `DEP_DOCTOR_TESTS_USE_LIVE_API=true`.

## 9. Pinned versions

claude-agent-sdk 0.2.200 (bundled Claude Code CLI 2.1.353), mcp 2.4.0, httpx2 2.18.1, pydantic 2.14.4, pydantic-settings 2.16.4, anyio 4.16.0; dev: pytest 9.2.0, ruff 0.17.8, mypy 2.5.0, jsonschema 4.26.0; uv 0.14.0. The exact set is in `pyproject.toml` and `uv.lock`.
