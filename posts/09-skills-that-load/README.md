# Post 9: skills that really load

A hands-on lesson in which you take an AI agent that never opens its guidelines, and fix it in six small steps. It is for Python developers who already know the basics of the Claude Agent SDK. **Written for claude-agent-sdk 0.2.205.**

## Why this exists

Companies write their rules down and hand them to an AI agent as "skills": short guides that the agent opens when it needs them. It sounds safe, and it fails in silence. If the agent never finds a guide, or doesn't see why it should open it, nothing breaks. It decides without the rules, pays out money that it shouldn't, and reports that it followed the guidelines.

This folder makes that happen every time, on your own machine and for free, so that you can see the damage, repair it, and prove that the repair holds. What you learn is how to check that an agent has its rules before it starts, how to know afterwards whether it used them, and which rules belong in code instead.

The blog post [Skills that really load](https://seanreed1111.github.io/blog/claude-agent-sdk-skills-that-really-load/) shows the finished code and goes two steps further. The [repository's README](../../README.md) lists the other posts.

## Tech stack at a glance

| Technology | Version | Why |
|---|---|---|
| Python | 3.12+ | Tested on 3.12, 3.13 and 3.14 |
| [claude-agent-sdk](https://pypi.org/project/claude-agent-sdk/) | **0.2.205** | The subject: its skills, plugins, permissions and hooks. Bundles the Claude Code CLI 2.1.358 |
| pydantic / pydantic-settings | 2.14.4 / 2.17.0 | All configuration in one object, read once at startup |
| anyio | 4.17.0 | The async runtime |
| uv | 0.14.0 | Installs, locks and runs everything |
| pytest | 9.2.0 | The checks after each step, offline and free |
| ruff / mypy | 0.17.8 / 2.5.0 | Lint, format and strict type checks |

Exact pins are in [`pyproject.toml`](pyproject.toml) and [`uv.lock`](uv.lock).

## How it works

You start from a broken help desk agent and its two skills. After each step, a check plays whole jobs with your version and tells you what is still missing.

```mermaid
flowchart LR
    Y["workbench/<br/>your agent and its skills"] --> C["the real Claude Code CLI"]
    C <--> M["a scripted model that takes<br/>descriptions literally"]
    C --> D[("an in-memory help desk")]
    D --> K{"lesson check N"}
    M --> K
    K -- "what is missing" --> Y
```

| Step | What goes wrong in silence | What you add |
|---|---|---|
| 1 | The model is never told that there are skills | A plugin, the tool `Skill`, a list of names |
| 2 | Nobody knows whether a skill was opened | A record of every skill that was |
| 3 | The model sees no reason to open one | Descriptions that say when |
| 4 | The skill points to a file that the model can't read | Read access to the skills folder only |
| 5 | A skill disappears later | A free check before the first ticket |
| 6 | The model skips the rules, or ignores them | Code that refuses the refund |

**[Start the lesson](docs/lesson-skills-that-really-load.md).** [docs/architecture.md](docs/architecture.md) explains the finished agent and the lab, with code references.

## Setup and usage

You need [uv](https://docs.astral.sh/uv/) 0.14.0. You don't need an API key. The commands are for WSL on Windows, and work on Linux and macOS too.

```bash
git clone https://github.com/seanreed1111/claude-agent-sdk-walkthrough
cd claude-agent-sdk-walkthrough/posts/09-skills-that-load
uv sync

uv run lesson start      # your copy of the broken agent and its skills, in workbench/
uv run lesson run        # what it says, and what it really did
uv run lesson check 1    # is step 1 done?
uv run lesson answer 1   # what step 1 changes in the finished code
uv run lesson steps      # all finished steps, side by side
uv run lesson further plugin    # what the post adds: a plugin from somebody else, or long-day
```

The finished agent, `src/skills_that_load/answers/step_6/`, is written to work with the real API too. That costs money, and hasn't been tried yet. Set `cwd` in its options to an empty folder, as [`tests/live/test_live_desk.py`](tests/live/test_live_desk.py) does, because the model can read every file in the folder where it works. Its settings use the `SKILLS_THAT_LOAD_` prefix:

| Variable | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | not set | Your key. Without it the bundled CLI uses its own login |
| `SKILLS_THAT_LOAD_MODEL` | `claude-sonnet-5-5` | A full model name |
| `SKILLS_THAT_LOAD_MAX_TURNS` | `60` | Turn limit for one run |
| `SKILLS_THAT_LOAD_MAX_BUDGET_USD` | `1.00` | One run ends once it has spent more than this |

## Testing

```bash
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest                              # offline: no key, nothing leaves your machine
uv run pytest tests/test_sdk_facts.py      # what the SDK itself does. Run it after raising the pin
```

The tests also play the checks on every finished step. Each one has to pass its own step and fail the next. And 12 typical mistakes are built into the finished steps one at a time, and a check has to notice each.

The model is scripted. So these tests show what the SDK and the CLI do, and that your code holds on a bad day. They can't show how often a real model opens a skill, and that hasn't been measured. One opt-in test plays the main job with the real model. It hasn't been run yet, and can cost up to $1.00 plus one response:

```bash
SKILLS_THAT_LOAD_TESTS_USE_LIVE_API=true uv run pytest -m live -s
```

CI runs lint, types and the offline tests on Python 3.12, 3.13 and 3.14, plus zizmor and gitleaks for the whole repository. Fake secrets contain `FAKEFAKEFAKE`.

## License

[MIT](LICENSE)
