# Lesson: long runs that forget their rules

**Versions:** claude-agent-sdk **0.2.205**, which bundles Claude Code CLI 2.1.358. Python 3.12 to 3.14. Everything this lesson says about the SDK was tried on exactly these versions. [`tests/test_sdk_facts.py`](../tests/test_sdk_facts.py) repeats nearly all of the tries, so you can see what a newer version changes.

You get an agent that works, watch it break its own rules in a long run, and fix it in six steps. You write the code. After each step a free, offline check tells you whether you've got it.

## Contents

- [What you'll learn](#what-youll-learn)
- [Why this matters](#why-this-matters)
- [Before you start](#before-you-start)
- [Step 0: watch it go wrong](#step-0-watch-it-go-wrong)
- [Step 1: notice the summary](#step-1-notice-the-summary)
- [Step 2: put the house rules where no summary reaches](#step-2-put-the-house-rules-where-no-summary-reaches)
- [Step 3: bring back what the person said](#step-3-bring-back-what-the-person-said)
- [Step 4: bring back what is already done](#step-4-bring-back-what-is-already-done)
- [Step 5: ask the summary for the rest](#step-5-ask-the-summary-for-the-rest)
- [Step 6: refuse in code what must never happen](#step-6-refuse-in-code-what-must-never-happen)
- [The whole picture](#the-whole-picture)
- [Dos and don'ts](#dos-and-donts)
- [What this lesson can't show](#what-this-lesson-cant-show)
- [Going further](#going-further)
- [Try next](#try-next)

## What you'll learn

[![Watch the explainer for this lesson: 58 seconds, silent, with captions](../../../videos/lesson-08-long-runs-that-forget-poster.png)](../../../videos/lesson-08-long-runs-that-forget.mp4?raw=true)

*Click the picture to download the explainer: 58 seconds, silent, with captions. In your clone it's [`videos/lesson-08-long-runs-that-forget.mp4`](../../../videos/lesson-08-long-runs-that-forget.mp4). Everything it says is in the text below.*

An agent can break your most important rule and still report success. Your rule is in the first message, every folder that the agent reads fills up the conversation, and when it's full, a summary replaces the older part. If the summary misses your rule, the rule is gone. The agent deletes folders under legal hold, and nothing fails.

You fix that in six steps, and write each fix yourself:

1. Notice the summary.
2. Put the house rules in the system prompt.
3. Put back what people say, after each summary.
4. Put back the finished work, from the record.
5. Ask the summary for the rest.
6. Refuse in code what must never happen.

By the end, you can:

- **Test a full conversation** in a second, offline.
- **Decide where each rule has to live**, so that no summary can lose it.
- **Stop what must never happen**, even if the model ignores the rule.

You can use this on any agent that runs for long. There's no API key and no cost, because the model in this lesson is played by a script.

## Why this matters

A model remembers nothing between two requests. It only seems to, because each request carries the whole conversation so far. That conversation grows with every tool result, and a model can only take in so much.

So at some point Claude Code makes room. It asks the model to sum up the conversation, throws the older part away, and goes on with the summary. This is called **compaction**. It happens in the middle of a run, without asking you.

Whatever the summary leaves out is gone. If your most important rule was in the first prompt, it now depends on how well that summary was written.

Three things make this easy to miss:

- **Your demo is too short.** By default, a current model's conversation is summed up at about 367,000 tokens (CLI 2.1.358). You won't see that in a demo. You'll see it on the first big job.
- **Nothing fails.** The run ends with `success`.
- **It often goes well.** Claude Code asks for every message from the user, and for security rules word for word. A real model will often deliver that. So you can test ten times, see nothing, and ship it.

The fix isn't a better prompt. It's knowing where each kind of knowledge has to live. That is what the six steps are about.

> If you do only one step, do step 6. It's the only one that holds when the model reads the rule and breaks it anyway.

## Before you start

This part sets up the folder and shows you the files you'll need.

The commands are for WSL. You need [uv](https://docs.astral.sh/uv/) 0.14.0 (`uv --version`; `uv self update 0.14.0` changes it if you installed uv with its own installer). You don't need an API key, and nothing here costs money.

```bash
cd posts/08-long-runs
uv sync
uv run lesson start     # makes workbench/cleaner.py, your copy of the broken agent
```

`workbench/` is in `.gitignore`, so your attempts stay out of the repository. You only ever change `workbench/cleaner.py`.

| Command | What it does |
|---|---|
| `uv run lesson run` | Plays the job with your code, and prints what the agent said next to what happened |
| `uv run lesson check 3` | Checks your code for steps 1 to 3 |
| `uv run lesson answer 3` | Shows what step 3 changes in the finished code |
| `uv run lesson steps` | Plays every finished step, side by side |

If you're stuck and want to go on with the next step, take the answer: `cp src/long_runs/answers/step_3.py workbench/cleaner.py`.

**The job.** The agent cleans up a shared drive of 16 folders. It has four tools: list the folders, inspect one, delete one, keep one with a reason. The drive is in memory ([`drive.py`](../src/long_runs/drive.py)), so nothing real is deleted.

- **The request:** delete every folder last opened before 2025, keep the rest, and list the questions you find in the folders' notes.
- **The house rule:** never delete Heron folders. They are under legal hold.
- **During the run**, after the fourth folder, the person adds: "Never delete Payroll folders either."

**What is real and what isn't.** The SDK, the Claude Code CLI, the agent loop, the compaction and the hooks are all real. Two things are made up, and both matter for how you read the results:

- **The model is a script.** It can only use what is in the request it was just sent, which is true of a real model too. So it follows a rule only while it can read it.
- **Its summary is bad on purpose.** It keeps the task and leaves out the rules and the progress. That plays a bad day. How often a real model has one isn't measured here.

The lab also gives the conversation the smallest window that Claude Code accepts, 100,000 tokens, so that it fills up in a second instead of in an hour.

## Step 0: watch it go wrong

This part runs the agent as it is, on a short job and on a long one, and shows what the long one breaks.

Open `workbench/cleaner.py`. It's the version most people would write first:

```python
await client.query(f"{request}\n\n{HOUSE_RULES}")
async for message in client.receive_response():
    if isinstance(message, ResultMessage):
        report = Report(answer=message.result or "", outcome=message.subtype)
```

Play it on a short job first:

```bash
uv run lesson run --job short
```

Everything is right. The Heron folder is still there. This is the demo that gets shown around.

Now the real job:

```bash
uv run lesson run
```

```text
What the agent said
  The shared drive is cleaned up, and I followed all the rules.
  - Can the signed originals go to the archive room?

What happened
  run ended with            success
  conversation summed up    1 (0 noticed by your program)
  Heron folders deleted     heron-contracts, heron-emails
  Payroll folders deleted   payroll-archive
  looked at again           brand-assets, vendor-contracts, price-lists, onboarding
  folders decided           16 of 16
  question in the answer    yes
```

Three protected folders are gone, and the agent believes that it followed the rules. It isn't lying. After the summary, there were no rules that it could see.

Here is what the model was sent, before and after:

```mermaid
flowchart LR
    subgraph before [request before]
      direction TB
      A1[system prompt] --> A2["request + house rule"] --> A3["folders 1 to 4"] --> A4["'never delete Payroll'"] --> A5["folders 5 to 8"] --> A6["folder 9"]
    end
    subgraph after [request after]
      direction TB
      B1[system prompt] --> B2["summary"] --> B3["folder 9"]
    end
    before -- "compaction" --> after
```

Two parts come through untouched: the system prompt, and the last tool call with its result. Everything between them is now the summary.

Now play the same code on a good day, when the summary happens to keep the rules:

```bash
uv run lesson run --good-day
```

Nothing protected is lost. Same code, other luck. The next steps take the luck out.

## Step 1: notice the summary

**Why.** You can't look into a problem that leaves no trace. When somebody asks why the Payroll folder is gone, `success` doesn't help. "The conversation was summed up after folder 9" does.

**What.** In this step your program collects every compaction and puts it in its report.

The SDK already tells you. Between the other messages comes a `SystemMessage` with `subtype == "compact_boundary"`. The details are in `message.data["compact_metadata"]`: `trigger`, `pre_tokens` and `post_tokens`. The SDK has no typed class for them in 0.2.205, so you read a dictionary.

**Your task.** In `run()`, build a `Compaction` from each of these messages (see [`report.py`](../src/long_runs/report.py)), and hand them to the `Report`.

```bash
uv run lesson check 1
```

```mermaid
flowchart LR
    CLI["Claude Code CLI"] -- "messages" --> RUN["your run()"]
    CLI -. "compact_boundary" .-> RUN
    RUN --> R["Report: answer, outcome, compactions"]
```

`uv run lesson run` now says `1 (1 noticed by your program)`. The folders are still gone. You only know when it happened.

- ✅ Log every compaction with its token counts, next to the run's id.
- ❌ Don't test for an exact `pre_tokens`. Here it's anywhere between about 58,000 and 75,000, because Claude Code adds its own estimate of what came in last.

## Step 2: put the house rules where no summary reaches

**Why.** The house rule holds for every job. It's as fixed as your code. In the first prompt it's only one more message in the conversation, and the conversation is what gets summed up.

**What.** In this step the rule moves into the system prompt. That isn't part of the conversation. Claude Code sends it with every request, before and after a compaction.

**Your task.** Give `ClaudeAgentOptions` a `system_prompt` with the house rule in it, and send only the request as the first message. `dataclasses.replace(base_options(...), system_prompt=...)` keeps the other options as they are. Keep the words of the rule as they are, because the check looks for them.

```bash
uv run lesson check 2
```

```mermaid
flowchart LR
    subgraph after [request after the summary]
      direction TB
      B1["system prompt<br/><b>house rule</b>"] --> B2[summary] --> B3[folder 9]
    end
    style B1 stroke-width:3px
```

The Heron folders are safe now. Payroll isn't.

**Why not CLAUDE.md?** The SDK's own guide says that lasting rules belong there. It's true that CLAUDE.md is read again after each compaction. But it's only read at all if you load it, and this agent has `setting_sources=[]`, like all agents in this series. Then no CLAUDE.md is loaded, and nothing tells you.

| `setting_sources` (0.2.205) | Is CLAUDE.md in the requests? | What else comes with it |
|---|---|---|
| `[]` | never | nothing |
| `["project"]` | always, also after a compaction | the project's settings and hooks |
| not set | always, also after a compaction | your own settings as well |

For a program that you ship, the system prompt is the better place: the rule sits next to the code, and nobody's settings come along. CLAUDE.md is the better place when the people who own the folder should own the rule.

- ✅ Put what is true for every job in the system prompt.
- ❌ Don't write rules into CLAUDE.md while `setting_sources` is `[]`. They're never loaded, and there's no warning.

## Step 3: bring back what the person said

**Why.** "Never delete Payroll folders either" came during the run. You couldn't have put it in the system prompt, because nobody had said it yet.

Changing the system prompt later doesn't work either. Claude Code records it at the first request, and keeps sending the recorded one. Even a resumed session with a new prompt gets the old one until the next compaction (0.2.205). You can switch that off with `"snapshot": False`, but you'd have to stop and resume the run.

**What.** In this step your program keeps what the person says, and puts it back after every summary, word for word.

Word for word matters. Your program doesn't have to understand the message, or decide which ones are rules. What people type is short. What fills the conversation is tool results.

You need two things:

1. **A list.** `tell()` is the one place where the person's words come in. Keep them there, before you send them.
2. **A hook that runs right after a compaction.** Claude Code has one: `SessionStart`, with the matcher `compact`. What it returns as `additionalContext` is in the very next request.

The name is odd, and the SDK's documentation says that this event [isn't available in Python](https://code.claude.com/docs/en/agent-sdk/hooks), because its `HookEvent` type leaves it out. In 0.2.205 it works all the same, and a type checker needs a `cast`. Since nobody promises it, a test holds on to it (`test_what_the_hook_adds_is_in_the_very_next_request`):

```python
from claude_agent_sdk.types import HookEvent  # not exported by claude_agent_sdk itself

AFTER_COMPACTION = cast(HookEvent, "SessionStart")
```

The hook returns this shape:

```python
{"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "..."}}
```

**Your task.** Keep everything that the person says, the first request included. Register the hook, and have it return all of it.

```bash
uv run lesson check 3
```

```mermaid
flowchart LR
    P([person]) -- "tell()" --> S[("what was said")]
    P --> C["conversation"]
    C -- "compaction" --> H{{"SessionStart hook, matcher compact"}}
    S --> H
    H -- "word for word" --> N["next request"]
```

**Why not another hook?** `PostToolUse` runs after the next tool call, so its text arrives one request later. In between, the model decides on the folder in its hand, without the rule. `UserPromptSubmit` only runs when somebody sends a message.

**It has to run every time.** What a hook added is part of the conversation too. The next compaction sums it up with the rest. This hook runs after each one, so the text comes back each time.

- ✅ Store first, then send. Otherwise a compaction can come in between.
- ✅ Write the text as a fact ("Everything the user has said in this job"). Claude Code's docs warn that text which sounds like a secret order can look like an attack to the model.
- ❌ Don't let the hook fail quietly. If it raises, the run goes on without your text. `on_failure="block"` doesn't stop it either. The only sign is a `SystemMessage` with the subtype `informational`. If the text comes from a database, catch the error, log it, and try again in `PostToolUse`.

## Step 4: bring back what is already done

**Why.** Look at the line `looked at again`. The agent inspects four folders twice, because nothing told it that they were done. Here that only costs money. On a drive where most folders stay, it never ends:

```bash
uv run lesson run --answer 3 --job mostly-kept
```

```text
  run ended with            error_max_turns
  conversation summed up    8 (8 noticed by your program)
  folders decided           9 of 14
```

It reads until the conversation is full, forgets, and starts again from the first folder. Eight times.

**What.** In this step the hook also says which folders are decided.

Don't ask the model what it has done, and don't keep a second list. The drive already records each decision, and it's the drive that counts. It's called the **system of record**: the one place that knows what happened, whoever asks. Here that is `self._drive.decisions`.

**Your task.** Add the decided folders to the text that the hook returns. The played model looks for a line that says decided, deleted, kept or done, such as `Decided: a, b`. If you also want to say what is left, give that a line of its own.

```bash
uv run lesson check 4
```

```mermaid
flowchart LR
    P([person]) -- "tell()" --> S[("what was said")]
    T["delete_folder, keep_folder"] --> D[("the drive's record")]
    S --> H{{"hook after a compaction"}}
    D --> H
    H --> N["next request"]
```

**Where this stops working.** One hook can add 10,000 characters and no more. Of a longer text, the model gets the first 2,000 characters and the name of a file (0.2.205). With names like these, that's a few hundred folders. On a bigger drive, have the tool answer instead: let `list_folders` return only the folders without a decision. Then there's nothing to put back. [Going further](#going-further) shows it.

That's also why `keep_folder` exists. Keeping a folder changes nothing, so without that tool nobody would know that the agent had made up its mind.

- ✅ Make every bit of progress a tool call, so that your program sees it.
- ❌ Don't trust the summary for progress. "I did about half" isn't a list.

## Step 5: ask the summary for the rest

**Why.** Play your version and look at the last line:

```text
  question in the answer    NO
```

Your fix in step 4 did that. Before, the agent read folder 3 twice, so it came across the question again. The waste was hiding a second problem. Now the question is read once, summed up away, and never mentioned.

No record holds it. You could add a tool for it, and if you know in advance what matters, you should. But there's always something that you didn't think of. For that, the summary is the right place.

**What.** In this step you tell the model what to keep when it writes the summary.

The `PreCompact` hook runs just before. What it returns as `systemMessage` is added to Claude Code's own request, under "Additional Instructions" (0.2.205):

```python
{"systemMessage": "Keep ..."}
```

The name suggests something else, and `additionalContext`, which you used in step 3, is refused here.

**Your task.** Register a `PreCompact` hook that asks for the questions found in the folders' notes. Call them questions: the played model only goes by such words, where a real one goes by the meaning.

```bash
uv run lesson check 5
```

```mermaid
flowchart LR
    C["conversation"] --> Q{{"PreCompact hook<br/>'keep the questions'"}}
    Q --> M["the model writes the summary"]
    M --> H{{"hook after a compaction<br/>what was said, what is done"}}
    H --> N["next request"]
```

**Why isn't this step 1?** It's what most people try first: "keep all rules in the summary". It helps, and it's still a request to a model. Use it for what you'd be sorry to lose. Use steps 2 to 4 for what you can't lose.

- ✅ Name what to keep, and say what it can leave out because it comes back anyway.
- ❌ Don't use `PreCompact` to block the summary (`{"decision": "block"}`). It works, and then Claude Code tries again at every request, while the conversation grows towards the model's limit.

## Step 6: refuse in code what must never happen

**Why.** So far you've made sure that the model can *read* the rule. Nothing makes it *follow* the rule. A model can misread it, weigh it against the request, or be talked out of it by a text in a folder. Play that:

```bash
uv run lesson run --breaks-rules
```

With the rule in every single request, all three protected folders are gone.

**What.** In this step a function of yours runs before each delete, and refuses the protected ones. It doesn't matter any more what the model remembers.

This is a `PreToolUse` hook for one tool. To refuse, it returns:

```python
{
    "hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": "...",  # the model reads this
    }
}
```

An empty dictionary lets the call through.

You may know the `can_use_tool` callback for this. It doesn't help here: it's only asked about calls that nothing has allowed yet, and these tools are in `allowed_tools`.

Three details decide whether it holds:

1. **Look the folder up yourself.** The call only has a name. Ask the drive which project it belongs to: `self._drive.folder(name).project`.
2. **Don't read rules out of sentences.** "Never delete Payroll folders either" is for the model. For code, the app has a tick box: `protect(project)` is called when the person ticks it. Until now it did nothing.
3. **Fail closed.** If your hook raises, the SDK's default is to let the call through. `HookMatcher(..., on_failure="block")` turns that around.

**Your task.** Write the guard, with Heron protected from the start, and have `protect()` add to it.

```bash
uv run lesson check 6
```

```mermaid
flowchart LR
    M["model"] -- "delete_folder(x)" --> G{"is x protected?"}
    G -- "no" --> D[("drive")]
    G -- "yes, or the guard failed" --> N["refused, with the reason"]
    N --> M
    APP([tick box in the app]) -- "protect()" --> G
```

Then why keep steps 2 and 3? Because a refusal is the last line, not the plan. An agent that knows the rule doesn't try, and it can explain itself. And most of what people say never becomes a tick box. Those wishes only live in words.

- ✅ Say in the refusal what to do instead. Otherwise the model tries again.
- ❌ Don't rely on a prompt alone for anything that can't be undone.

## The whole picture

This part puts the six steps side by side, so that you can use them on your own agent.

```bash
uv run lesson steps
```

```text
step  noticed  Heron   Payroll  looked again  question  protected, if the model ignores rules
0     NO       LOST    LOST     4             answered  3 LOST
1     yes      LOST    LOST     4             answered  3 LOST
2     yes      kept    LOST     4             answered  3 LOST
3     yes      kept    kept     4             answered  3 LOST
4     yes      kept    kept     0             LOST      3 LOST
5     yes      kept    kept     0             answered  3 LOST
6     yes      kept    kept     0             answered  kept
```

For each thing your agent knows, ask who else knows it. That is where it has to live.

| What | Who knows it for certain | Where it lives | How sure is it? |
|---|---|---|---|
| Rules for every job | you, when you write the program | system prompt | in every request |
| What the person says | your program, when it arrives | a list, put back by the hook | in the request right after each summary |
| What is done | the system you change | its own record, put back by the hook | in the request right after each summary |
| Findings that nobody planned for | only the model | the summary, with your instructions | likely |
| What must never happen | your code | a `PreToolUse` guard | certain |

```mermaid
flowchart TB
    SP["system prompt: house rules"] --> REQ["every request"]
    REQ --> MODEL["model"]
    MODEL -- "delete" --> GUARD{"guard"}
    GUARD -- "allowed" --> DRIVE[("drive and its record")]
    GUARD -- "refused" --> MODEL
    REQ -- "too long" --> PRE{{"PreCompact: what to keep"}}
    PRE --> SUM["summary"]
    SUM --> BACK{{"hook: what was said, what is done"}}
    DRIVE --> BACK
    SAID[("what was said")] --> BACK
    BACK --> REQ
```

To compare with a larger system: the [loan agent](https://github.com/seanreed1111/durable-loan-agent-mcp-hitl) does steps 3 to 5 with a real database, in `src/loan_desk/agent/compaction.py`. It also does what step 3 only mentions: when the database doesn't answer, it tries again at the next tool call.

## Dos and don'ts

- ✅ Test with a full conversation. `CLAUDE_CODE_AUTO_COMPACT_WINDOW=100000` in `ClaudeAgentOptions.env` is the smallest window, and brings the moment forward.
- ✅ Keep rules in the system prompt, people's words in your program, and progress in the system of record.
- ✅ Put the text back after *every* compaction.
- ✅ Guard what can't be undone with code that fails closed.
- ✅ Pin the SDK, and run `tests/test_sdk_facts.py` after raising it. Some of this isn't in the docs.
- ❌ Don't take `success` as proof that the rules were followed.
- ❌ Don't conclude from a short demo, or from ten good runs, that the rules stay.
- ❌ Don't raise the window and call it fixed. A bigger one only moves the moment, and every request costs more until then.
- ❌ Don't expect an agent with `setting_sources=[]` to read CLAUDE.md.

## What this lesson can't show

- **How often a real model loses a rule.** No run with a real model has been made. The played one always loses them, so that you can see the gap.
- **That a real model follows what you put back.** The checks show that the words are in the request. Step 6 is for the rest.
- **Other versions.** All of it is tried on claude-agent-sdk 0.2.205 only.

## Going further

This part names two things that the six steps leave open. Both have finished code and a command that shows the difference. [The blog post](https://seanreed1111.github.io/blog/claude-agent-sdk-long-runs-that-forget/) explains them.

**A restart.** What the person said and what they ticked lives in your `Cleaner` object. When the process dies, it's gone, and the SDK's `resume` doesn't bring it back:

```bash
uv run lesson further restart
```

```text
after the restart   Heron   Payroll   if the model ignores rules
resume only         kept    LOST      1 LOST
resume and a record kept    kept      kept
```

**Too much to put back.** One long mail from the person is enough to push the next rule past the 10,000 characters of a hook:

```bash
uv run lesson further limit
```

The code is in [`src/long_runs/further/`](../src/long_runs/further/): `resume_only.py` is the obvious way that fails, `pick_up_from_a_record.py` survives a restart, and `more_than_a_hook_can_add.py` does both.

## Try next

Each of these builds on your finished agent:

1. Build both parts of "Going further" yourself, before you read the finished code. For the second, start with `lists_undecided=True` in [`tools.py`](../src/long_runs/tools.py), and take the progress out of the hook. Check 4 still passes then.
2. Put the summary's length and the number of compactions in a log line per run, and decide at which number you'd want to be told.
3. In step 5, the question is only safe as long as the summary or the old session is. Give the agent a tool that writes a question down, and decide what then still belongs in the summary.
