# Post 1: a dependency audit agent

A small AI agent that checks a Python project's dependencies for outdated versions and known security problems, built step by step with the Claude Agent SDK for Python as a teaching example for developers.

## Why this exists

Most Python projects pin their dependencies and then forget them. Old pins pile up, and some of those old versions have published security advisories. Checking them by hand is slow, so it rarely happens.

This folder builds an agent, `dep-doctor`, that reads a project's `pyproject.toml` and reports what is out of date and what is risky. It is also a walkthrough of the Claude Agent SDK: the same agent grows over five parts, and each part lives on its own branch so you can read or run any stage. Every part is tested without an API key.

This is the code behind [Build a real agent with the Claude Agent SDK for Python, step by step](https://seanreed1111.github.io/blog/claude-agent-sdk-walkthrough/), the first post in the series. The [repository's README](../../README.md) lists the others.

## Tech stack at a glance

| Technology | Version | Why |
|---|---|---|
| Python | 3.12+ | Modern typing (`Protocol`, `match`), tested on 3.12, 3.13 and 3.14 |
| [claude-agent-sdk](https://pypi.org/project/claude-agent-sdk/) | 0.2.200 | Runs the agent loop; bundles the Claude Code CLI 2.1.353, so no Node install |
| anyio | 4.16.0 | The async runtime the SDK uses |
| [mcp](https://pypi.org/project/mcp/) | 2.4.0 | The official MCP Python SDK, used to write the standalone OSV server |
| httpx2 | 2.18.1 | Async HTTP for the PyPI lookups, with a mock transport for offline tests |
| pydantic | 2.14.4 | Typed, validated data |
| pydantic-settings | 2.16.4 | All configuration in one typed object, read once at startup |
| uv | 0.14.0 | Installs, locks and runs everything |
| pytest | 9.2.0 | Offline tests, plus opt-in live tests |
| ruff / mypy | 0.17.8 / 2.5.0 | Lint, format and strict type checks |
| zizmor / gitleaks | 1.33.1 / 8.30.1 | CI checks for workflow security and committed secrets |

Exact pins are in [`pyproject.toml`](pyproject.toml) and [`uv.lock`](uv.lock).

## The five parts

Each branch holds the finished code for that part. This folder holds the same code as part 5, the final one. On a branch the code sits at the root of the repository, not in a folder.

| Part | Branch | What it adds | Status |
|---|---|---|---|
| 1 | [`part-1-first-agent`](https://github.com/seanreed1111/claude-agent-sdk-walkthrough/tree/part-1-first-agent) | `query()` vs `ClaudeSDKClient`, the agent loop, streaming messages | Done |
| 2 | [`part-2-tools-and-permissions`](https://github.com/seanreed1111/claude-agent-sdk-walkthrough/tree/part-2-tools-and-permissions) | Built-in Read and Glob tools, permission modes, a `can_use_tool` callback and a hook that blocks `.env` reads | Done |
| 3 | [`part-3-custom-tools`](https://github.com/seanreed1111/claude-agent-sdk-walkthrough/tree/part-3-custom-tools) | A `pypi_latest_version` tool served as an in-process MCP server | Done |
| 4 | [`part-4-external-mcp`](https://github.com/seanreed1111/claude-agent-sdk-walkthrough/tree/part-4-external-mcp) | A separate OSV vulnerability MCP server over stdio or HTTP | Done |
| 5 | [`part-5-validation`](https://github.com/seanreed1111/claude-agent-sdk-walkthrough/tree/part-5-validation) | Pydantic tool inputs and a validated, structured final report | Done |

## How it works (part 5, final)

The agent's final answer is now data: an `AuditReport` that the SDK forces into a JSON schema and the CLI validates with Pydantic. Tool inputs are validated the same way, so a malformed package name never reaches PyPI or OSV. The full walkthrough of every piece is in [docs/architecture.md](docs/architecture.md).

```mermaid
flowchart LR
    U[dep-doctor audit PATH] --> O[build_options]
    O --> Q["query()"]
    Q --> C[bundled Claude Code CLI]
    C <--> M[Claude model]
    M -- Read / Glob --> G{hook, rules, can_use_tool}
    G --> T[Read / Glob]
    M -- "pypi_latest_version (PackageQuery)" --> D[in-process server 'deps']
    D --> P[(pypi.org)]
    M -- "query_vulnerabilities (validated args)" --> X[osv-mcp server]
    X --> OSV[(api.osv.dev)]
    M -- StructuredOutput --> C
    C -- ResultMessage.structured_output --> V{AuditReport.model_validate}
    V --> TBL[table and --json file]
```

- [`src/dep_doctor/models.py`](src/dep_doctor/models.py) holds `PackageQuery` (tool input) and `AuditReport` (final output).
- [`src/dep_doctor/tools.py`](src/dep_doctor/tools.py) passes `PackageQuery.model_json_schema()` to `@tool`. Pass the schema dict, not the class: the SDK turns a Pydantic class into an empty schema.
- [`src/osv_mcp/server.py`](src/osv_mcp/server.py) puts the same rules on its parameters with `Annotated[str, Field(...)]`.
- [`src/dep_doctor/options.py`](src/dep_doctor/options.py) sets `output_format={"type": "json_schema", "schema": AuditReport.model_json_schema()}`; [`src/dep_doctor/agent.py`](src/dep_doctor/agent.py) validates `ResultMessage.structured_output`.

```bash
uv run dep-doctor audit examples/sample-project --json report.json
```

To reach the OSV server over HTTP instead of stdio, start it in a second terminal first:

```bash
uv run osv-mcp --http            # serves http://127.0.0.1:8765/mcp
DEP_DOCTOR_OSV_USES_HTTP=true uv run dep-doctor audit examples/sample-project
```

## Setup

You need [uv](https://docs.astral.sh/uv/) 0.14.0 and a Claude API key (or a logged-in Claude Code account).

```bash
git clone https://github.com/seanreed1111/claude-agent-sdk-walkthrough
cd claude-agent-sdk-walkthrough/posts/01-audit-agent
uv sync
```

Give it your key in one of three ways:

1. An environment variable: `export ANTHROPIC_API_KEY=...`
2. A `.env` file in the folder you run from (it is gitignored): `ANTHROPIC_API_KEY=...`
3. Your own `ApiKeyProvider`, for a keyring or secret manager:

```python
from pydantic import SecretStr


class KeyringProvider:
    def api_key(self) -> SecretStr | None:
        return SecretStr(my_keyring.get("anthropic"))
```

With no key at all, the bundled CLI falls back to its own `claude login`.

All other settings use the `DEP_DOCTOR_` prefix, for example `DEP_DOCTOR_MODEL`, `DEP_DOCTOR_MAX_TURNS` and `DEP_DOCTOR_MAX_BUDGET_USD` (default `0.50`; a run ends once it has passed this, so the last response can take it a little over). See [`src/dep_doctor/config.py`](src/dep_doctor/config.py). The code never reads environment variables directly; a ruff rule and a test enforce that.

## Usage

```bash
# Show the agent's options without calling Claude (no key needed)
uv run dep-doctor audit examples/sample-project --print-options

# One-shot audit with query()
uv run dep-doctor audit examples/sample-project

# Audit, then a follow-up question in the same session with ClaudeSDKClient
uv run dep-doctor chat examples/sample-project --follow-up "Which upgrade should I do first?"
```

A run costs real money on your API key. Each run stops at `DEP_DOCTOR_MAX_BUDGET_USD`.

## Testing

```bash
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest            # offline: no key, no network
```

Live tests call the real API and are skipped unless you opt in:

```bash
DEP_DOCTOR_TESTS_USE_LIVE_API=true uv run pytest -m live
```

CI runs lint, types and offline tests on Python 3.12, 3.13 and 3.14, plus zizmor and gitleaks. Live tests never run in CI. Fake secrets in tests contain `FAKEFAKEFAKE`, which the gitleaks config allows.

## License

[MIT](LICENSE)
