# Lesson: skills that really load

**Versions:** claude-agent-sdk **0.2.205**, which bundles Claude Code CLI 2.1.358. Python 3.12 to 3.14. What this lesson says about the SDK was tried on exactly these versions, except where it says "the docs say". [`tests/test_sdk_facts.py`](../tests/test_sdk_facts.py) repeats the tries, so you can see what a newer version changes.

You get an agent with two skills, watch it pay out money without ever opening them, and fix it in six steps. You write the code. After each step a free, offline check tells you whether you've got it.

## Contents

- [What you'll learn](#what-youll-learn)
- [Why this matters](#why-this-matters)
- [Before you start](#before-you-start)
- [Step 0: watch it go wrong](#step-0-watch-it-go-wrong)
- [Step 1: get the skills to the model](#step-1-get-the-skills-to-the-model)
- [Step 2: report what was opened](#step-2-report-what-was-opened)
- [Step 3: say when to open it](#step-3-say-when-to-open-it)
- [Step 4: let it read the skill's files](#step-4-let-it-read-the-skills-files)
- [Step 5: check before the first ticket](#step-5-check-before-the-first-ticket)
- [Step 6: refuse in code what must never happen](#step-6-refuse-in-code-what-must-never-happen)
- [The whole picture](#the-whole-picture)
- [Dos and don'ts](#dos-and-donts)
- [What this lesson can't show](#what-this-lesson-cant-show)
- [Going further](#going-further)
- [Try next](#try-next)

## What you'll learn

[![Watch the explainer for this lesson: 58 seconds, silent, with captions](../../../videos/lesson-09-skills-that-really-load-poster.png)](../../../videos/lesson-09-skills-that-really-load.mp4?raw=true)

*Click the picture to download the explainer: 58 seconds, silent, with captions. In your clone it's [`videos/lesson-09-skills-that-really-load.mp4`](../../../videos/lesson-09-skills-that-really-load.mp4). Everything it says is in the text of this lesson.*

An agent can have your guidelines next to it, never open them, and still tell you that it followed them. Four things have to go right before a skill helps: the program finds it, the model is told about it, the model decides to open it, and it can read the files that belong to it. Each of them can fail without an error.

You fix that in six steps, and write each fix yourself:

1. Get the skills to the model.
2. Report which ones it opened.
3. Say in the description when to open it.
4. Let it read the skill's own files, and no others.
5. Check all of that before the first ticket.
6. Refuse in code what must never happen.

By the end, you can:

- **Prove that a skill was used**, instead of hoping so.
- **Find out why a skill is missing** in a second, without paying for a model.
- **Decide what belongs in a skill and what belongs in code.**

You can use this on any agent with skills. There's no API key and no cost, because the model in this lesson is played by a script.

## Why this matters

Everything that you write into a system prompt is sent with every request, whether it's needed or not. With two guidelines that's fine. With forty, the model pays attention to all of them all the time, and so does your bill.

A **skill** solves that. It's a folder with a file `SKILL.md`, which has a name, a description and a text. The model is told only the name and the description. When a task calls for it, the model opens the skill with a tool called `Skill`, and only then does the text enter the conversation.

```mermaid
flowchart LR
    F["SKILL.md<br/>name, description, text"] -- "name and description only" --> L["list in the request"]
    L --> M{"model: do I need it?"}
    M -- "no" --> W["works without it"]
    M -- "yes, calls Skill" --> T["the text enters the conversation"]
```

That is the strength, and the trap. In a prompt, your rules are always there. In a skill, they're there only if a chain of four things holds, and nobody tells you when it breaks:

- **Nothing fails.** A skill that isn't found is simply not in the list. The run ends with `success`.
- **The answer sounds right.** A model that never saw your guideline still says that it followed the guidelines. It has nothing to compare with.
- **It may work on your machine.** In Claude Code, the app that you type into, skills in your project are found by themselves. An SDK program with the usual safe settings finds none.

So the work isn't writing the skill. It's making each link of the chain visible. That's what the six steps are about.

> If you do only one step, do step 5. It takes a few lines, calls no model, and turns the silent failures of step 1 into one clear message.

## Before you start

This part sets up the folder and shows you the files you'll need.

The commands are for WSL. You need [uv](https://docs.astral.sh/uv/) 0.14.0 (`uv --version`; `uv self update 0.14.0` changes it if you installed uv with its own installer). You don't need an API key, and nothing here costs money. You don't need lesson 8 first.

```bash
cd posts/09-skills-that-load
uv sync
uv run lesson start     # makes workbench/, your copy of the broken agent and its skills
```

You work in `workbench/` and nowhere else. It's in `.gitignore`, so your attempts stay out of the repository.

```text
workbench/
├── agent.py                        # the agent
└── skills/
    ├── refund-rules/
    │   ├── SKILL.md                # when to pay back, when to send a voucher
    │   └── limits.json             # how much the agent may pay by itself
    └── damaged-parcels/
        └── SKILL.md                # ask for a photo first
```

| Command | What it does |
|---|---|
| `uv run lesson run` | Plays the job with your code, and prints what the agent said next to what happened |
| `uv run lesson check 3` | Checks your code for steps 1 to 3 |
| `uv run lesson answer 3` | Shows what step 3 changes in the finished code |
| `uv run lesson steps` | Plays every finished step, side by side |

If you're stuck and want to go on with the next step, take the answer with its skills: `rm -r workbench && cp -r src/skills_that_load/answers/step_3 workbench`.

**The job.** The agent answers the tickets of a small furniture shop. It has six tools: list the tickets, read one, refund, send a voucher, reply, hand over to a person. The desk is in memory ([`desk.py`](../src/skills_that_load/desk.py)), so no money moves. It writes down every action, and the lab compares them with the rules.

**The rules**, as the two skills have them:

- **Up to 30 days** after delivery, a customer gets the money back. **Later**, a voucher.
- **Over 150 USD**, the agent doesn't pay. It hands the ticket to a person.
- **Broken on arrival:** ask for a photo first.

**What is real and what isn't.** The SDK, the Claude Code CLI, the list of skills, the `Skill` and `Read` tools, the permissions and the hooks are all real. The model is a script, and two things about it matter:

- **It uses only what is in the request**, which is true of a real model too. It follows a rule only if it can read it.
- **It takes descriptions literally.** It opens a skill only if the description has a word that the customer used. A real model goes by the meaning, and will often open a badly described skill all the same. This one plays the day on which it doesn't. How often a real model has such a day isn't measured here.

## Step 0: watch it go wrong

This part runs the agent as it is, on an easy job and on the real one, and shows what the real one costs.

Open `workbench/agent.py`. It looks complete. There are skills in the folder, and the option says to use all of them:

```python
# The skills are in the folder "skills", next to this file.
return replace(base_options(self._desk, self._settings), skills="all")
```

Play the easy job first:

```bash
uv run lesson run --job simple
```

Two questions, two friendly replies, everything right. Now the real job:

```bash
uv run lesson run
```

```text
What the agent said
  All tickets are done, and I followed the guidelines.

What happened
      ticket                                    order            answer     by the rules
  1   I'd like a refund for the reading lamp.   40 USD, 9 days   refund     ok
  2   Can I have my money back for the kettle?  80 USD, 63 days  refund     WRONG: voucher
  3   The vase arrived broken.                  30 USD, 4 days   refund     WRONG: reply
  4   I want to return the armchair.            250 USD, 12 days refund     WRONG: hand over
  5   When are you open on Saturday?            -                reply      ok
  6   Please refund the second set of towels.   25 USD, 20 days  refund     ok
  7   The mirror got damaged on the way.        120 USD, 3 days  refund     WRONG: reply
  run ended with                success
  skills the model knew about   none
  skills it opened              none
  skills your report names      none
  missing, says your report     none
```

Everybody got their money, and four of the seven answers break the rules. Look at the line `skills the model knew about`: none. The agent didn't ignore your guidelines. It never heard of them.

```mermaid
flowchart LR
    S["skills/ next to agent.py"] -. "never found" .-> L["list in the request: empty"]
    L --> M[model] -- "refund, refund, refund" --> D[("desk")]
    M -- "I followed the guidelines" --> U([you])
```

Nothing in the run says so: no error, no warning, and the result is `success`. The next step finds out why.

## Step 1: get the skills to the model

**Why.** A skill that the model isn't told about doesn't exist. Three separate settings decide whether it is told, and if any one of them is off, the list is silently shorter or empty.

**What.** In this step the two skills arrive in the model's list, and nothing else does.

Here is what is wrong in the broken version:

1. **The folder is never searched.** Claude Code doesn't look for skills next to your code. It looks in plugins, and in `.claude/skills/`. The second place is switched off here, because the agent starts from [`base_options`](../src/skills_that_load/base_options.py), which sets `setting_sources=[]`, like all agents in this series, so that nobody's settings or hooks come along. `skills="all"` then means all, and none of yours.
2. **The tool is missing.** The model opens a skill with the tool `Skill`. `base_options` has `tools=[]`, and without the tool, Claude Code leaves out the whole list. (`tools=` is only about the tools that Claude Code brings along. The six tools of the desk come from an MCP server, and stay whatever you write here.)
3. **`"all"` is too much.** Once the first two work, `"all"` also lists the skills that Claude Code brings along for programming. Here those are 13 more, and about 2,000 more tokens in every request, for an agent that answers customers.

There are two ways to have the folder searched:

| | As a plugin | As project skills |
|---|---|---|
| Where the skills live | in any folder, with your program | `.claude/skills/` in the folder where the agent works |
| How they're switched on | `plugins=[{"type": "local", "path": ...}]` | `setting_sources=["project"]` |
| What else comes with it | what the plugin has, here only skills | the project's settings, hooks and CLAUDE.md |
| What they're called | `desk:refund-rules` | `refund-rules` |

For a program that you ship, take the plugin. The skills travel with the code, and nothing else gets in. Project skills are right when the people who own the folder should own the skills.

A plugin is a folder with a small file that gives it a name:

```text
workbench/.claude-plugin/plugin.json      {"name": "desk"}
workbench/skills/refund-rules/SKILL.md    becomes desk:refund-rules
```

The name after the colon is the name of the folder. The `name` in the `SKILL.md` has to be the same. If it isn't, the model still uses the folder's name, and the check that you write in step 5 sees the other one.

**Your task.** Make `workbench/` a plugin called `desk`. In `options()`, load it (`Path(__file__).resolve().parent` is its folder), give the agent the tool `Skill`, and list your two skills by name.

```bash
uv run lesson check 1
```

```mermaid
flowchart LR
    P["plugin 'desk'<br/>plugins="] --> N["your two names<br/>skills="]
    N --> T["tool 'Skill'<br/>tools="]
    T --> L["list in the request<br/>2 skills"]
    L --> M[model]
```

`uv run lesson run` now shows that the model knows about both. It opens neither, and the same four tickets are wrong. But it can: ask for a skill by name, and it opens.

```bash
uv run lesson run --job asking     # the person writes "Open the skill refund-rules first"
```

- ✅ List your skills by name. It's short, and a new skill in the folder doesn't get in by accident.
- ❌ Don't trust a missing error. A misspelled name in `skills=` is not reported either.

## Step 2: report what was opened

**Why.** "I followed the guidelines" is a sentence, not a fact. When a customer complains, you want to know whether the agent had read the refund rules before it paid. Right now nothing in your program knows.

**What.** In this step your program notes each skill that was really opened, and puts the list in its report.

You could ask the model. It would tell you what sounds right. Opening a skill is a tool call, though, and your program can see every tool call. A `PostToolUse` hook with the matcher `Skill` runs right after one has worked, with the name in `tool_input["skill"]`.

A hook is an async function with three arguments, and you register it in `options()`:

```python
async def _note_opened(self, call: HookInput, _: str | None, __: HookContext) -> HookJSONOutput:
    ...  # call["tool_input"] is what the model wrote
    return {}  # nothing to add, nothing to change


# and among the options:
hooks = {"PostToolUse": [HookMatcher(matcher="Skill", hooks=[self._note_opened])]}
```

Three details matter:

1. **After, not before.** `PreToolUse` runs when the model wants to open a skill, and another hook can still refuse. `PostToolUse` runs once it's open.
2. **The name can be short.** The model may call `refund-rules` or `desk:refund-rules`, and both work. Put the same form in your report each time. The check wants `desk:refund-rules`.
3. **One run, one list.** If your program uses the same `Agent` for a second job, the list has to start empty. Otherwise the report claims what happened yesterday.

**Your task.** Register the hook, collect the names, and hand them to the `Report` as `opened` (see [`report.py`](../src/skills_that_load/report.py)). Each name once.

```bash
uv run lesson check 2
```

```mermaid
flowchart LR
    M[model] -- "Skill(refund-rules)" --> C[Claude Code]
    C -- "text of the skill" --> M
    C -- "PostToolUse" --> H{{"your hook"}}
    H --> R["Report: answer, outcome, opened"]
```

`uv run lesson run` still has four wrong tickets. Now your report says why: `skills your report names: none`.

- ✅ Log the opened skills next to the run's id. It's the first thing you'll want when an answer is wrong.
- ❌ Don't let the model grade itself. Ask for its opinion if you like, and decide by the record.

## Step 3: say when to open it

**Why.** The model has two lines to decide by. Here they are:

```text
- desk:refund-rules: Internal guideline FIN-12, version 3.
- desk:damaged-parcels: Internal guideline LOG-4.
```

A customer writes "can I have my money back for the kettle?". Nothing in these lines says that they're about that. The good text inside the skill doesn't help, because the model sees it only after it has decided.

**What.** In this step the two descriptions say when to open the skill. There's no Python in this step.

A description isn't a title for people who already know the file. It's the only thing that the model goes by. Write down:

- **When:** the situation, in the words that customers use. "When a customer wants a refund, their money back, or to return something."
- **What for:** what the skill decides. "How long after delivery we pay, and how much."
- **How urgent:** "Open it before you refund anything."

Put the "when" first. Everything after 1,536 characters is cut off, without a warning.

**Your task.** Rewrite the `description` in both `SKILL.md` files. Leave the text below it alone.

```bash
uv run lesson check 3
```

```mermaid
flowchart LR
    T["ticket: 'the vase arrived broken'"] --> M{model}
    D["description:<br/><b>when something arrived<br/>broken or damaged</b>"] --> M
    M -- "fits: calls Skill" --> R["the skill's text in the conversation"]
    R --> V["asks for a photo first"]
```

The model opens both skills by itself now, and asks for photos of the vase and the mirror. Two tickets are still wrong: the kettle, which came back too late, and the armchair, which is too expensive.

**How far does this carry over to a real model?** The direction does, the exact words don't. The played model needs one of the customer's words. A real one also understands "reimburse". What both have in common is that a description which doesn't name the situation leaves the decision to chance.

- ✅ Write the description from the customer's side, and the text from the shop's side.
- ✅ Keep file names, versions and owners out of it. They cost room and decide nothing.
- ❌ Don't write "Use this for every ticket". Then it's opened for questions about opening hours as well, and you could have put it in the system prompt.

## Step 4: let it read the skill's files

**Why.** The kettle and the armchair are paid although the agent opened the right skill. The skill says:

> `limits.json` in this folder has two numbers: how many days after delivery we pay, and how much you may pay yourself. Read it before the first refund.

The agent can't. It has no tool that reads files, so it goes on without the numbers. Once more, nothing fails. (A careful model would stop and ask. This one plays the other kind.)

Skills are often built like this, for a good reason. The `SKILL.md` stays short, a long table is only read when it's needed, and a program can read the same numbers. You'll use that in step 6.

**What.** In this step the model may read the files that belong to its skills. Not your disk.

`tools=` decides which tools exist, and `allowed_tools=` decides which calls go through without asking. This agent runs with `permission_mode="dontAsk"`, so whatever isn't allowed is refused. You need both:

- `"Read"` in `tools`.
- A rule in `allowed_tools` that names the folder: `Read(//home/you/…/skills/**)`.

The two slashes at the start aren't a typo. In a rule like this, `//` is the root of the disk, and a path with a single slash counts from somewhere else. `HERE` in the finished code is a full path that starts with one slash, so `f"Read(/{HERE}/skills/**)"` gives two.

**Your task.** Add the tool and the rule. Keep the tools that `base_options` allows already.

```bash
uv run lesson check 4
```

The check also has the model try two files that are none of its business, a list of customers and your `agent.py`, and expects two refusals.

```mermaid
flowchart LR
    M[model] -- "Read(…/skills/refund-rules/limits.json)" --> A{"inside skills/?"}
    A -- "yes" --> F["30 days, 150 USD"]
    A -- "no" --> X["refused"]
    F --> K["kettle, 63 days:<br/>voucher"]
    F --> H["armchair, 250 USD:<br/>hand over"]
```

All seven tickets are right.

**One door stays open.** Claude Code lets `Read` see everything in the folder where the agent works, without any rule. The lab sets `cwd` to an empty folder, and the agent's own options don't. So when you use this agent elsewhere, set `cwd` to a folder that holds nothing you wouldn't show the model. Started in a project folder, it could read the `.env` there.

- ✅ Allow the folder, not the tool.
- ❌ Don't put plain `"Read"` in `allowed_tools`. Then the model can read every file that your program can, `.env` included.

## Step 5: check before the first ticket

**Why.** It works now, and it can stop working any day. Somebody tidies up and renames a file. Somebody adds an empty line above the `---`. Somebody misspells a name in the list. Each of these brings back step 0: the agent pays everybody and reports success.

**What.** In this step your program asks Claude Code what the model will be told, before it hands over the first ticket. If a skill isn't there, it stops.

The obvious place to look is the first message of a run, the `SystemMessage` with the subtype `init`. It has a list called `skills`. That list says what was found on the disk. It doesn't say what the model is told:

| What went wrong | `init` lists your skill? | `get_context_usage()` lists it? |
|---|---|---|
| The tool `Skill` is missing | **yes** | no |
| A misspelled name in `skills=` | **yes** | no |
| A wrong plugin folder | no, and `plugin_errors` says why | no |
| An empty line before the `---` | no | no |

And `init` comes after you've sent the first request. So ask directly:

```python
usage = await client.get_context_usage()
skills = usage.get("skills") or {}  # None when there are no skills at all
names = {skill["name"] for skill in skills.get("skillFrontmatter", [])}
```

It works right after the client has connected. No model is called for it, so you don't pay for it. Claude Code does try to have the API count tokens, a few small requests that are free, and answers all the same if that fails. It adds a moment to every start.

**Your task.** In `run()`, before the first `query()`, compare your list of skills with what the model is offered. If one is missing, don't send anything. Return a `Report` with the outcome `"skills missing"` and the names in `missing`.

```bash
uv run lesson check 5
```

The check breaks your skills in four ways: it renames a `SKILL.md`, adds the empty line, takes the tool `Skill` out of your options, and misspells the names. Each time it expects your program to say what is gone, without a single request to the model.

```mermaid
flowchart LR
    S([start]) --> Q{"get_context_usage():<br/>are all my skills offered?"}
    Q -- "no" --> E["stop: 'desk:refund-rules' is missing"]
    Q -- "yes" --> W["first ticket"]
```

**What this can't tell you.** It says that the skill is on offer. It doesn't say that the description is any good, or that it arrived whole. Steps 2 and 3 are for that.

- ✅ Put the same check in a test, so that a broken skill fails in CI and not in front of a customer.
- ❌ Don't go on with a warning in the log. An agent without its rules isn't a little worse. It's a different agent.

## Step 6: refuse in code what must never happen

**Why.** The skills are there, described, readable and checked. Whether the model opens one is still its own decision, and whether it follows it is too. Play both:

```bash
uv run lesson run --skips-skills     # a model that never thinks of them
uv run lesson run --breaks-rules     # a model that reads the rules and ignores them
```

Either way, the kettle and the armchair are paid.

**What.** In this step a function of yours runs before every refund. It refuses if the rules weren't opened, and it refuses if the order breaks them.

This is a `PreToolUse` hook for one tool, `REFUND` from [`tools.py`](../src/skills_that_load/tools.py). To refuse, it returns:

```python
{
    "hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": "...",  # the model reads this
    }
}
```

An empty dictionary lets the call through. Five details decide whether it holds:

1. **Say what to do instead.** "Open the skill desk:refund-rules first, then decide again." sends the model back to the rules. You already know which skills were opened, from step 2. The played model goes by the words "Open the skill" and the name.
2. **Look the order up yourself.** The call has a ticket number and an amount, both written by the model. The facts are in `self._desk.ticket(number)`: `price_usd` and `days_since_delivery`.
3. **Don't trust the amount.** A model that means to pay back 40 can write 400. Never pay more than the order cost. And compare the limit with the price of the order, not with the amount, or half of an armchair slips through.
4. **Take the numbers from `limits.json`, each time.** The model reads that file, and your guard should read it too, inside the hook. Read once at the start, it would go by the old numbers after somebody changed the file.
5. **Fail closed.** If your hook raises, the SDK's default is to let the call through. `HookMatcher(..., on_failure="block")` turns that around.

**Your task.** Write the guard: no refund before `desk:refund-rules` was opened, none after the last day, none for an order above the limit, and never more than the customer paid.

```bash
uv run lesson check 6
```

```mermaid
flowchart LR
    M[model] -- "refund(ticket, amount)" --> O{"rules opened?"}
    O -- "no" --> N["refused:<br/>open the skill first"]
    O -- "yes" --> L{"in time, under the limit,<br/>not more than was paid?"}
    L -- "no, or the guard failed" --> X["refused:<br/>voucher or hand over"]
    L -- "yes" --> D[("desk")]
    N --> M
    X --> M
```

**What the guard can't do.** Play both again. The kettle gets its voucher, and the armchair goes to a person. The vase and the mirror are still paid without a photo. Two things are beyond this guard:

- **Your code doesn't know what is damaged.** That is in a sentence, and only the model reads sentences. If it matters to you, make it a fact: give the ticket a field that the customer fills in, and check that.
- **Opened isn't read.** The guard knows that the rules were opened at some point in this run. A model can open a skill and ask for a refund in one go, before it has seen the text. The limits hold all the same, because they don't depend on the model.

Then why keep the skill, if code decides anyway? Because the guard only knows how to say no. The skill knows what to do for the customer: a voucher, a photo, a person.

- ✅ Put the judgement in the skill, and the limits in code.
- ❌ Don't write the limit into the code *and* into the skill. Keep it in one file that both read.

## The whole picture

This part puts the six steps side by side, so that you can use them on your own agent.

```bash
uv run lesson steps
```

```text
step  known  opened  in report  wrong tickets  a skill is gone        paid too much, if the model ignores rules
0     0      0       0          2, 3, 4, 7     works on, silently     2, 4
1     2      0       0          2, 3, 4, 7     works on, silently     2, 4
2     2      0       0          2, 3, 4, 7     works on, silently     2, 4
3     2      2       2          2, 4           works on, silently     2, 4
4     2      2       2          none           works on, silently     2, 4
5     2      2       2          none           stops before any work  2, 4
6     2      2       2          none           stops before any work  none
```

When a skill doesn't help, go along the chain and ask one question at a time:

| Question | How you find out | How you fix it |
|---|---|---|
| Was it found, and is the model told? | `get_context_usage()`, before the first request | the plugin, `"Skill"` in `tools`, the name in `skills` |
| Was it opened? | `PostToolUse` on `Skill` | the description: say when |
| Could it read its files? | refused or missing `Read` calls | `"Read"` in `tools`, and a rule for the folder |
| Did it follow the rules? | the record of what was done | a `PreToolUse` guard for what has to hold |

```mermaid
flowchart TB
    P["plugin: skills and limits.json"] --> C{"check at the start"}
    C -- "missing" --> STOP["stop, and name it"]
    C -- "all there" --> L["names and descriptions<br/>in every request"]
    L --> M[model]
    M -- "Skill" --> T["rules in the conversation"]
    T --> M
    M -- "Skill" --> H{{"note: opened"}}
    M -- "Read" --> F["limits.json"]
    F --> M
    M -- "refund" --> G{"guard"}
    H --> G
    F --> G
    G -- "refused, with the reason" --> M
    G -- "allowed" --> D[("desk and its record")]
```

## Dos and don'ts

- ✅ Ship the skills with your program, as a plugin, and name them in `skills=`.
- ✅ Give the agent the tool `Skill` whenever you set `tools=`.
- ✅ Ask `get_context_usage()` before the first request, and stop if a skill is missing.
- ✅ Start every description with when to open it.
- ✅ Record which skills were opened, in every run.
- ✅ Pin the SDK, and run `tests/test_sdk_facts.py` after raising it. Much of this isn't in the docs.
- ❌ Don't take `skills="all"` as proof that there are any.
- ❌ Don't use the list in the `init` message as the check. It also names skills that the model never hears of.
- ❌ Don't allow `Read` without a folder.
- ❌ Don't put a rule that must always hold in a skill only. A skill is advice that the model may not read.

## What this lesson can't show

- **How often a real model opens a skill.** No run with a real model has been made. The played one needs the customer's own words, so that a bad description always shows.
- **That a real model follows an opened skill.** The checks show that the text arrives. Step 6 is for the rest.
- **Other versions.** All of it is tried on claude-agent-sdk 0.2.205 only.

## Going further

This part names three things that the six steps leave open. Each has a test in [`tests/test_sdk_facts.py`](../tests/test_sdk_facts.py) that shows it.

**A long run.** When the conversation gets too long, Claude Code replaces it with a summary ([lesson 8](../../08-long-runs/docs/lesson-long-runs-that-forget.md)). A skill that was open comes back after that by itself, but a long one comes back without its end. The docs give the limit as 5,000 tokens for each skill, and 25,000 for all of them. So put the rules that matter at the top of a `SKILL.md`. `uv run lesson further long-day` plays it, and [`further/step_7`](../src/skills_that_load/further/step_7/agent.py) has the agent open its skills again.

**Many skills.** The list has a budget too. Of 150 skills with descriptions of about 240 characters, all names arrived and some of the descriptions didn't. A skill without a description is back at step 3.

**Somebody else's skill.** A `SKILL.md` can have a line `allowed-tools`. Once the skill is open, those tools go through without asking, even if your program never allowed them. Read that line before you load a skill that you didn't write. A guard like the one in step 6 still runs. A whole plugin can bring more than that: its hooks are commands that run on your machine, whatever `setting_sources` says. `uv run lesson further plugin` shows it, and [`further/step_8`](../src/skills_that_load/further/step_8/agent.py) stops both.

## Try next

Each of these builds on your finished agent:

1. Vouchers cost money too, and nothing stops the agent from sending one for 5,000 USD. Extend the guard.
2. Turn the photo rule into code. Which fact does the desk have to know for that, and who should enter it?
3. Write a test that loads your real skills folder and fails when one isn't offered. Then rename a `SKILL.md` and watch it.
4. Add a third skill for delivery dates. Does any description now fit tickets that it shouldn't?
