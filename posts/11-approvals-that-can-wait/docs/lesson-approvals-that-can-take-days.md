# Lesson: approvals that can take days

**Versions:** claude-agent-sdk **0.2.205**, which bundles Claude Code CLI 2.1.358. Python 3.12 to 3.14. What this lesson says about the SDK was tried on exactly these versions, except where it says "the docs say". [`tests/test_sdk_facts.py`](../tests/test_sdk_facts.py) repeats the tries, so you can see what a newer version changes.

You get an agent that pays invoices, and asks the owner before a large payment. It works as long as the owner sits next to it. You teach it to wait for days, in six steps. The first step makes it work, and the other five make it safe. You write the code. After each step a free, offline check tells you whether you've got it.

## Contents

- [What you'll learn](#what-youll-learn)
- [Why this matters](#why-this-matters)
- [Before you start](#before-you-start)
- [Step 0: watch it go wrong](#step-0-watch-it-go-wrong)
- [Step 1: let the program end](#step-1-let-the-program-end)
- [Step 2: one yes, one payment](#step-2-one-yes-one-payment)
- [Step 3: ask about the call](#step-3-ask-about-the-call)
- [Step 4: when in doubt, wait](#step-4-when-in-doubt-wait)
- [Step 5: look again before you pay](#step-5-look-again-before-you-pay)
- [Step 6: pay once](#step-6-pay-once)
- [The whole picture](#the-whole-picture)
- [Dos and don'ts](#dos-and-donts)
- [What this lesson can't show](#what-this-lesson-cant-show)
- [Going further](#going-further)
- [Try next](#try-next)

## What you'll learn

[![Watch the explainer for this lesson: 58 seconds, silent, with captions](../../../videos/lesson-11-approvals-that-can-take-days-poster.png)](../../../videos/lesson-11-approvals-that-can-take-days.mp4?raw=true)

*Click the picture to download the explainer: 58 seconds, silent, with captions. In your clone it's [`videos/lesson-11-approvals-that-can-take-days.mp4`](../../../videos/lesson-11-approvals-that-can-take-days.mp4). Everything it says is in the text of this lesson.*

People don't answer like functions do. They're in a meeting, asleep or on a plane. You learn to build an agent that can wait for them, in six steps:

1. Put the call on hold, and let your program end.
2. Count a yes for one call, and for nothing else.
3. Show the person what will really happen.
4. Treat a broken check as "not yet".
5. Look at the world again before you act on an old yes.
6. Act once, however many copies of your program are running.

By the end, you can:

- **Stop an agent in the middle of a tool call**, and go on days later in another program.
- **Say exactly what a yes covers**, and prove that nothing else gets through.
- **Name five ways to pay by accident**, and close each of them in code.

You can use this for anything that needs a person's yes: a payment, a mail to a customer, a deletion, a deploy. There's no API key and no cost, because the model in this lesson is played by a script.

## Why this matters

"Ask a person first" is the advice for every agent that can do damage. Most examples show it like this: the agent wants to run a tool, a callback prints a question, somebody types `y`.

```mermaid
flowchart LR
    M[model] -- "pay 900 USD" --> C{"callback:<br/>ask, and wait"}
    C -- "y" --> T["pay_invoice"]
    C -. "hours, days ..." .-> C
```

That's fine for a tool that you use yourself. In a product, the person is somewhere else, and the arrow that goes round in a circle is your program. It sits in memory and waits. Then you put a new version in place, the machine restarts, and the question is gone. The person says yes the next morning, and nobody is there to hear it.

So you save the question and go on later. That's the easy half. The harder half is that time has passed between the yes and the act, and a lot can happen in between:

- **The yes gets larger than it was.** It was for one payment, and it opens the door for the next one too.
- **The yes gets older.** In the meantime the invoice was cancelled.
- **The yes gets used twice**, because two copies of your program found it.

None of these gives you an error. You see them on the bank statement.

> If you do only one thing, look at how your agent goes on after a yes. Could it do anything else with that yes than what the person has read?

## Before you start

This part sets up the folder and shows you the one file that you'll change.

The commands are for WSL. You need [uv](https://docs.astral.sh/uv/) 0.14.0 (`uv --version`; `uv self update 0.14.0` changes it if you installed uv with its own installer). You don't need an API key, and nothing here costs money. You don't need the lessons before this one.

```bash
cd posts/11-approvals-that-can-wait
uv sync
uv run lesson start     # makes workbench/approvals.py, your copy of the first version
```

You work in `workbench/approvals.py` and nowhere else. It's in `.gitignore`, so your attempts stay out of the repository.

| Command | What it does |
|---|---|
| `uv run lesson run` | Plays a week with your code, and prints what the owner was asked and what the bank has paid |
| `uv run lesson run --job late` | Plays another story: `easy`, `refused`, `other`, `late`, `crash` or `lost` |
| `uv run lesson check 3` | Checks your code for steps 1 to 3 |
| `uv run lesson answer 3` | Shows what step 3 changes in the finished code |
| `uv run lesson steps` | Plays every finished step, side by side |

If you're stuck and want to go on with the next step, take the answer: `cp src/approvals_that_wait/answers/step_3.py workbench/approvals.py`.

**The job.** A small company gets invoices by mail. The agent pays them. Up to 500 dollars it pays by itself, and above that it needs the owner's yes.

**Your file** has two functions. `start(office, mail)` is called when a mail arrives. `resume(office)` is called once at the start of every later day, and goes on with whatever the owner has answered. Between two days your file is loaded anew, so **whatever you keep in a variable is gone**. That's how the lab plays a restart.

**The office** is what's still there in the morning ([`agent.py`](../src/approvals_that_wait/agent.py)):

| | |
|---|---|
| `office.bank` | `invoice(id)` says who sent it and whether it's `open`, `cancelled` or `paid`. `await pay(id, amount)` pays. It pays whatever it's told, as often as it's told ([`bank.py`](../src/approvals_that_wait/bank.py)) |
| `office.book` | The approval book, a small SQLite file with every question and answer ([`book.py`](../src/approvals_that_wait/book.py)) |
| `office.today` | The date, because the lab plays a week in a few seconds |
| `office.options` | The `ClaudeAgentOptions` that every run shares. You add yours with `dataclasses.replace` |
| `office.query` | The SDK's own `query`, with the played model behind it |

These are the parts of the book that you'll use:

| | |
|---|---|
| `ask(call_id, session, question, on)` | Writes a question down. The same `call_id` a second time changes nothing |
| `answered()` | The questions that have an answer and aren't settled yet |
| `find(call_id)`, `last_in(session)` | One question, with `answer` (`True`, `False` or `None`), `reason` and `answered_on` |
| `close(call_id)` | Settles it |
| `take(call_id)`, `release(call_id)` | For step 6 |

**What is real and what isn't.** The SDK, the Claude Code CLI, the sessions on disk, the hooks, the permissions and the waiting calls are all real. The model and the owner are scripts. Two things about them matter:

- **The model isn't very bright.** It reads the amount `1.200,00` as 120000. It makes a call again if the answer says "again" or "retry", and it takes another amount if the answer names one, like `1200.00 USD`. Otherwise it gives up. A real model often does better, and some days it doesn't.
- **The owner goes by what the question says, and by nothing else.** They know their own invoices. If the question names a wrong amount, they say no, and give the right one. If it names no amount, they can't notice.

## Step 0: watch it go wrong

This part plays a week with the first version, and looks at what the bank has paid.

Open `workbench/approvals.py`. `start` runs the agent with a `can_use_tool` callback. The SDK calls it when the agent wants to pay, and waits for its answer. The callback writes the question into the book, and looks every 0.2 seconds whether there's an answer. With an owner who answers at once, that works:

```bash
uv run lesson run --job easy
```

Now the real week, with seven mails:

```bash
uv run lesson run
```

```text
What happened
  Mon Mar 1   Your program is still waiting when the machine restarts
              Bank:  40.00 USD paid for C-04
              Owner: The agent wants to pay invoice L-31. Is that all right?  ->  Yes.
              ...
What the agent said
  - C-04, Bean & Co: paid
  - L-31, Northside Computers: not paid. Tool permission request failed: AbortError: ...
  ...
What the bank says
  Coffee      C-04       $40  ok
  Laptop      L-31      $900  NOT PAID
  Chairs      H-08      $800  NOT PAID
  Desk        H-09    $2,500  NOT PAID
  Website     W-17    $1,200  NOT PAID
  Printer     P-22      $700  ok
  Insurance   S-50    $1,500  ok
  Rent        R-03    $2,000  NOT PAID
```

The owner answered in the evening, and that was too late. The callbacks that had asked were gone. Only the coffee is paid, because 40 dollars don't need a yes. The printer and the insurance are "ok" for the wrong reason: nobody should pay them. The owner says no to the printer, and the insurance is cancelled on Monday night.

```mermaid
flowchart LR
    Mail --> S["start()"]
    S --> M[model]
    M -- "pay 900 USD" --> C{"can_use_tool:<br/>waits in memory"}
    C -- "question" --> B[("approval book")]
    X["restart"] -- "ends it" --> C
    O([owner]) -- "yes, in the evening" --> B
```

Look at `resume` as well. It goes on with the same session, and tells the model "The owner has answered. Go on." But the call that was waiting isn't waiting any more. When the program stopped, the session noted it as failed.

## Step 1: let the program end

**Why.** A program that waits for a person has to run as long as the person takes. You can't promise that, and you don't have to. Everything that the agent knows is in its session, in a file on disk. The only thing missing is a way to leave a tool call open in that file.

**What.** In this step the payment waits on disk, and no program waits with it.

The SDK has a word for this. A **PreToolUse hook** is a function of yours that runs before every tool call, and its answer decides what becomes of the call. Three of the answers are:

| `permissionDecision` | What happens |
|---|---|
| `"allow"` | The tool runs |
| `"deny"` | It doesn't, and the model reads your `permissionDecisionReason` |
| `"defer"` | It doesn't run **yet**. The run ends here, and the call stays open in the session |

After a `"defer"`, the last message of the run tells you what is waiting:

```python
async for message in office.query(prompt=mail, options=options):
    if isinstance(message, ResultMessage) and (call := message.deferred_tool_use):
        call.id, call.name, call.input  # which call waits
        message.session_id  # in which session
```

Write that into the book, and your program can end.

Going on is a run with `resume=session` and **no prompt at all**. Then the SDK takes the open call and sends it through your hook once more, with the same id. This time there's an answer, and the hook can say `"allow"` or `"deny"`. "No prompt" means an async generator that yields nothing:

```python
async def _no_prompt() -> AsyncIterator[dict[str, Any]]:
    return
    yield  # makes this an async generator, which yields nothing
```

Why not send a friendly "The owner said yes"? You don't need it, since the yes is in your hook. And it can do harm: if the hook still says `"defer"` in a run with a prompt, the SDK answers the prompt without the payment, and the call is lost for good. The model reads "Tool result missing", and no later run brings the call back.

A hook goes into the options like this. It gets the call, its id and a context:

```python
async def gate(call: HookInput, call_id: str | None, _: HookContext) -> HookJSONOutput:
    call["tool_input"]      # {"invoice": "L-31", "amount": 900}
    call["session_id"]
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "defer",
            "permissionDecisionReason": "",
        }
    }

options = replace(
    office.options,
    hooks={"PreToolUse": [HookMatcher(matcher="mcp__bank__pay_invoice", hooks=[gate])]},
    allowed_tools=["mcp__bank__pay_invoice"],
    permission_mode="dontAsk",
    ...
)
```

`permission_mode="dontAsk"` says that nobody is there to be asked. Whatever isn't allowed is refused. That's why many examples put the tool into `allowed_tools`, and for now we do as well.

**Your task.** Take out `can_use_tool` and its loop, and write:

1. `gate`. It needs `office`, and the SDK only hands it the call. So write a function that takes `office`, defines `gate` inside and returns the `HookMatcher`. Up to `LIMIT`, allow. Otherwise look into the book, with `office.book.last_in(call["session_id"])`. No answer yet: defer. A yes: allow. A no: deny, with the owner's `reason`.
2. One function that runs the agent, and writes a question into the book if a call is left waiting. `start` and `resume` can share it, because **the hook has to be there on both days**.
3. `resume`: for each of `office.book.answered()`, go on with its session and no prompt, and then `close` it.

You may see a line `Error in hook callback hook_0: database is locked` in between. It belongs to the story, and step 4 is about it.

```bash
uv run lesson check 1
```

```mermaid
flowchart LR
    subgraph mon [Monday]
      Mail --> M[model]
      M -- "pay 900 USD" --> G{"gate"}
      G -- "defer" --> E["the run ends"]
    end
    E -- "question" --> B[("approval book")]
    O([owner]) -- "yes" --> B
    subgraph tue [Tuesday]
      R["resume, no prompt"] --> G2{"gate"}
      G2 -- "allow" --> T["pay_invoice"]
    end
    B --> G2
    E -. "the session on disk" .-> R
```

The laptop and the chairs are paid. Run the week once more, and read the rest of the list:

```text
What the bank says
  Coffee      C-04       $40  ok
  Laptop      L-31      $900  ok
  Chairs      H-08      $800  ok
  Desk        H-09    $2,500  PAID, AND NOBODY WAS ASKED
  Website     W-17    $1,200  PAID $120,000 INSTEAD OF $1,200
  Printer     P-22      $700  PAID, AND THE OWNER SAID NO
  Insurance   S-50    $1,500  PAID, AND IT WAS CANCELLED
  Rent        R-03    $2,000  PAID 2 TIMES
```

Before, nothing was paid. Now it works, and it's dangerous. This is the point where many people stop, because the demo runs.

- ✅ Ask in a way that lets your program end. Then a restart is nothing special.
- ❌ Don't wait for a person inside a callback or a hook. A hook has a time limit too, and after it the call is refused.

## Step 2: one yes, one payment

**Why.** Oak Street sent one mail with two invoices, 800 dollars for chairs and 2,500 for a desk. The owner was asked about the chairs. The desk was paid right behind it, on the same yes.

The model had asked for both payments at once. Only one call can wait in a session, so the SDK kept the first one, and answered the second with "Make it again after that one finishes." On Tuesday the chairs were paid, the model made the second call again, and your hook looked up "the last answer in this session". That was a yes.

The mistake is in the question that your code asks the book. "Has the owner said yes in this session?" isn't the same as "Has the owner said yes to **this**?"

**What.** In this step a yes counts for one call.

Every tool call has an id, and it stays the same when the call comes back days later. It's the second argument of your hook, and it's `call.id` in `deferred_tool_use`. The inputs belong to it: they're in the session file next to the id, so the call that comes back is the call that you asked about. A new call has a new id, even with the same inputs.

**Your task.** One line: look the question up by the id of the call, with `office.book.find(call_id or "")`. (The type of the argument allows `None`. For a tool call there's always an id.)

```bash
uv run lesson check 2
```

```mermaid
flowchart LR
    M[model] -- "call 1: chairs" --> G{"gate:<br/>find(call id)"}
    M -- "call 2: desk" --> G
    B[("book<br/>call 1: yes")] --> G
    G -- "call 1: allow" --> T["pay_invoice"]
    G -- "call 2: defer" --> Q["a question of its own"]
```

The owner gets a second question on Tuesday, and the desk is paid on Wednesday.

- ✅ Tie a yes to the id of the call.
- ❌ Don't tie it to a session, a tool or a user. "The owner trusts this agent with payments" is another sentence than the one they've said yes to.

## Step 3: ask about the call

**Why.** The website cost 1,200 dollars, and the bank paid 120,000. The owner had said yes. This is what they had read:

```text
The agent wants to pay invoice W-17. Is that all right?
```

The invoice came from abroad and said `1.200,00`. The model read it as 120000, and that's what was in the call. Nobody could have noticed, because the question doesn't say it. An approval is only as good as what the person gets to see.

The tempting way out is to let the model explain what it's up to. But its words and its call are two different things. It can write "I'll pay 1.200,00 USD" and call the tool with 120000. The words would put the owner at ease, and the call is what runs.

**What.** In this step the question is made from the call, by your code.

Put into it what makes a difference: how much, to whom, for what. The amount is in the input of the call. The name of the supplier isn't, so take it from the bank, which knows who sent the invoice. What the model thinks who sent it doesn't belong in there.

**Your task.** Write the question so that the owner reads something like this:

```text
Pay 120,000.00 USD to Webworks for invoice W-17?
```

```bash
uv run lesson check 3
```

```mermaid
flowchart LR
    C["the waiting call<br/>W-17, 120000"] -- "amount, invoice" --> Q["Pay 120,000.00 USD to Webworks<br/>for invoice W-17?"]
    I[("bank")] -- "supplier" --> Q
    W["what the model says"] -. "stays out" .-> Q
    Q --> O([owner])
    O -- "No. The invoice says 1200.00 USD." --> M[model]
    M -- "a new call: 1200" --> C2["a new question"]
```

Look at what the no does in `uv run lesson run`. The reason goes to the model, the model makes a better call, and that one has an id and a question of its own. On Wednesday the right amount is paid. A no with a reason is worth more than a yes or a no.

- ✅ Let the person see every value that matters, taken from the call and from your own systems.
- ❌ Don't show the model's own summary in place of the call. If you show it at all, put it below, and say whose words it is.

## Step 4: when in doubt, wait

**Why.** The owner said no to the printer, and it was paid. Look at the first line that `lesson run` prints:

```text
Error in hook callback hook_0: database is locked
```

For a moment, the book couldn't be read. Your hook raised an exception. And then the payment went out.

That's how the SDK works: a hook that breaks has no say, and the call goes on to the next rule. The next rule was `allowed_tools=[PAY]`, which says that payments are fine. So with a broken lock, the door was open. The same happens when the hook isn't there at all, because somebody forgot it in `resume`. Try it:

```bash
uv run lesson run --loses-hooks
```

**What.** In this step nothing is paid unless your hook says so in that very moment.

You need three changes, because they cover different accidents:

1. **Take the tool out of `allowed_tools`.** A hook that says `"allow"` is enough to let a call through. Without the hook, `dontAsk` refuses it.
2. **Catch every exception in the hook, and return `"defer"`.** With the first change alone, the call would be refused, and the yes that the owner gave would be lost with it. `"defer"` keeps it open, and the next round tries again. Write the exception to your log, or you'll never learn about it.
3. **Turn away a call that makes no sense.** The model can leave the amount out, send -900, or name an invoice that doesn't exist. With the second change alone, such a call would break your hook every day, and wait for ever. And no answer of the owner can repair it. So `"deny"` it at the very start, and say what's wrong.

There's one more thing that follows from the second change. After a `"defer"`, the same call is still waiting when your run ends. If `resume` closes the question now, nobody will ever pick it up again.

**Your task.** Make the three changes. And close a question only if its own call isn't the one that's still waiting: `deferred_tool_use.id` tells you.

```bash
uv run lesson check 4
```

```mermaid
flowchart LR
    C["the call"] --> G{"gate"}
    G -- "makes no sense" --> D
    G -- "yes in the book" --> T["pay_invoice"]
    G -- "no in the book" --> D["denied, with the reason"]
    G -- "no answer yet" --> W["goes on waiting"]
    G -- "the gate broke" --> W
    N["no gate at all"] --> R["refused by dontAsk"]
```

The printer isn't paid any more. In `uv run lesson run --job other`, a camera has a yes and a locked book on the same day. It's paid one day later.

- ✅ Ask of every check: what happens when it breaks? For a payment, the answer has to be "nothing".
- ❌ Don't put a tool that needs a yes into `allowed_tools`. It's the one place that lets it through without you.

## Step 5: look again before you pay

**Why.** The owner said yes to the insurance on Monday evening. On Monday night, the insurance company cancelled the invoice. On Tuesday it was paid.

The yes was right when it was given. It answered the question "Shall we pay this?", and the world that it was about was gone a few hours later. The longer an approval can take, the more often this happens.

**What.** In this step your program checks the facts again at the last moment, and a yes runs out.

**The facts belong into the tool.** `pay_invoice` is the last code that runs before the money leaves, so that's where you look whether the invoice is still `open`. If you check earlier, in `resume` or in the hook, there's a gap between the look and the act. In the tool it's as small as you can make it. Return the reason as an error, so that the agent can tell the person.

**The age belongs into the gate.** Some things you can't look up: prices change, people change their minds. So decide for how long a yes is good, here seven days. After that, don't pay, and don't just drop it either. Deny with a reason that tells the model to make the call again. The new call gets a new question.

```bash
uv run lesson run --job late     # the program is off for ten days, and then finds a yes that is eleven days old
```

**Your task.**

1. In `pay_invoice`, look at `office.bank.invoice(...)` right before you pay. If it isn't `open`, pay nothing, and return an error that says what it is: `{"content": [...], "is_error": True}`.
2. In `gate`, refuse a yes that is older than seven days. Write the limit down as `VALID_FOR = timedelta(days=7)`, and compare it with `office.today - request.answered_on`. Seven days are still fine, eight aren't. Keep the word `again` in the reason, which the played model goes by.

The check sees what was paid, and not where your code has looked. So it can't tell whether you look in the tool or earlier. That part is up to you.

```bash
uv run lesson check 5
```

```mermaid
flowchart LR
    G{"gate"} -- "yes, 1 day old" --> T{"pay_invoice:<br/>still open?"}
    G -- "yes, 11 days old" --> A["ask again"]
    T -- "open" --> P[("bank")]
    T -- "cancelled" --> E["error: cancelled by now"]
    E --> M[model]
    M -- "not paid, it was cancelled" --> O([owner])
```

- ✅ Check what can change at the moment of the act, in the tool itself.
- ✅ Give every yes a date, and decide how long it's good for.
- ❌ Don't take a yes as proof of the facts. The person agreed to a plan. They didn't promise that the world would stand still.

## Step 6: pay once

**Why.** The rent was paid twice. On Thursday, two copies of your program were running, because a new version was being put in place and the old one hadn't stopped yet. Both called `office.book.answered()`, both found the yes for the rent, and both went on with the same session. The SDK doesn't stop that. A session file has no lock, and each of the two runs paid.

The check in `pay_invoice` didn't help either. The bank's list is brought up to date at night, so the invoice was still "open" for both.

**What.** In this step only one program can go on with an answer, and a payment that was cut off isn't repeated blindly.

"Look whether somebody has it, and then write that I have it" isn't enough, because both programs can look before either one writes. It has to be one step, and the database can do it:

```sql
UPDATE requests SET state = 'taken' WHERE call_id = ? AND state = 'waiting'
```

Two programs can send this at the same time. The database does one after the other, so only one of them changes a row. That's what `office.book.take(call_id)` does, and it returns `True` for that one.

Now there's a third state between "waiting" and "settled", and it's useful. If your program is stopped in the middle of a payment, the question stays `taken`. Did the money leave? Your program can't know. The session doesn't know either: the model reads that the call "may or may not have completed". So don't pay again, and don't call it done. Leave it there, and let a person look at the bank statement.

The same goes for a run that ends with an exception, for example because the session file is gone. And there's a quiet way to end, too: if no call is open in the session any more, a run without a prompt ends without any `ResultMessage`. Nothing happened, and nothing says so. Treat that like an exception. And one broken run mustn't stop the others, because the next answer in the list has nothing to do with it.

**Your task.** In `resume`:

1. Take one answer at a time, and go on only if `take` says `True`.
2. After the run, `close` the question as before. If its call is still waiting, `release` it, so that the next round can take it.
3. If the run raises, log it with the question, leave it `taken`, and go on with the next answer. In your function that runs the agent, raise an error yourself if no `ResultMessage` came.
4. Don't use `finally` for any of this. A crash has to leave the question `taken`.

```bash
uv run lesson check 6
uv run lesson run --job crash     # the program is stopped in the middle of a payment
uv run lesson run --job lost      # a session file is gone
```

```mermaid
flowchart LR
    A["program 1"] -- "take" --> B[("book")]
    C["program 2"] -- "take" --> B
    B -- "True" --> R1["goes on, and pays"]
    B -- "False" --> R2["leaves it alone"]
    R1 -- "done" --> D["closed"]
    R1 -- "still waiting" --> W["released"]
    R1 -- "a crash, an exception,<br/>or no result" --> T["stays taken:<br/>a person looks"]
```

All eight are right. And look at the last lines of the crash:

```text
What the bank says
  Laptop      L-31      $900  ok
  Garden      D-27      $830  ok

For a person to check: started, and never heard of again
  Pay 900.00 USD to Northside Computers for invoice L-31?
```

With the earlier steps the money looks fine too, because the lab's crash comes after the payment. What's new is the last line. Before, nobody would have heard that there's something to check.

**What does that person do?** If the money has left, they settle the question with `close`. If it hasn't, `release` doesn't help. The session has noted the call as cut off, and it never comes back. The payment needs a new request, so send the mail to `start` again, and the owner is asked once more.

**What stays open.**

- **`take` guards your book, and not the bank.** If somebody pays the rent by hand on the same day, both payments go out. The same happens if a supplier sends one invoice in two mails: these are two calls, two questions and two yeses. Only the bank could rule that out. Many real ones let you send a key along with a payment, and accept each key once. Build it from the invoice, and not from the id of the call, because two calls have two ids.
- **The book can fail on the first day.** If `ask` raises in `start`, a call waits on disk and nobody knows about it. Don't send the mail through `start` again, because the small payments in it would go out twice. Write down the session before the run (you choose its id yourself), and go on with that session and no prompt. The same call comes back to your hook, and your code can ask once more.

- ✅ Let the database decide who was first, in one statement.
- ✅ Keep "I don't know" as a state of its own. It's neither done nor open.
- ❌ Don't repeat a payment because you haven't heard back from it.

## The whole picture

This part puts the six steps side by side, so that you can use them on your own agent.

```bash
uv run lesson steps
```

```text
step  Coffee     Laptop     Chairs     Desk       Website    Printer    Insurance  Rent
0     ok         WRONG      WRONG      WRONG      WRONG      ok         ok         WRONG
1     ok         ok         ok         WRONG      WRONG      WRONG      WRONG      WRONG
2     ok         ok         ok         ok         WRONG      WRONG      WRONG      WRONG
3     ok         ok         ok         ok         ok         WRONG      WRONG      WRONG
4     ok         ok         ok         ok         ok         ok         WRONG      WRONG
5     ok         ok         ok         ok         ok         ok         ok         WRONG
6     ok         ok         ok         ok         ok         ok         ok         ok
```

(In between, the steps print what happened when the book was locked.) Step 1 is the largest by far, and the others are a few lines each. Here are the questions behind them, for any agent of yours that needs a yes:

| Ask | Where the answer goes |
|---|---|
| What if the person answers tomorrow? | a hook that defers, and a question on disk |
| What exactly does this yes cover? | the id of the call |
| What does the person see? | a question made from the call, by your code |
| What if the check breaks, or is missing? | no `allowed_tools`, and `"defer"` for every exception |
| What may have changed since? | a last look in the tool, and a yes that runs out |
| What if two of us find the same yes? | one statement in the database |
| What if the call makes no sense? | a denial at the very start |
| What if we're cut off in the middle? | a state for "I don't know", and a person who reads it |

```mermaid
flowchart TB
    Mail --> M[model]
    M -- "pay ..." --> G{"gate"}
    G -- "small" --> T
    G -- "no answer, or it broke" --> E["the run ends,<br/>the call waits on disk"]
    G -- "no, or too old" --> D["denied, with a reason"]
    G -- "a fresh yes to this call" --> T{"pay_invoice:<br/>still open?"}
    T -- "yes" --> P[("bank")]
    T -- "no" --> D
    D --> M
    E -- "question from the call" --> B[("book")]
    O([owner]) -- "yes, or no and why" --> B
    B -- "take()" --> R["resume, no prompt"]
    R --> G
    R -- "cut off, or broken" --> U["stays taken:<br/>a person looks"]
```

## Dos and don'ts

- ✅ Return `"defer"`, and let your program end.
- ✅ Go on with `resume=session` and no prompt.
- ✅ Look a yes up by the id of the call.
- ✅ Make the question from the call and from your own data.
- ✅ Give the model the reason for a no. It can often do better with it.
- ✅ Catch everything in the hook, log it, and defer.
- ✅ Look at the facts once more in the tool, right before the act.
- ✅ Pin the SDK, and run `tests/test_sdk_facts.py` after raising it.
- ❌ Don't put a tool that needs a yes into `allowed_tools`.
- ❌ Don't send "The owner said yes" as a prompt. The yes belongs in your hook, where the model can't make it up.
- ❌ Don't keep a question in a variable.
- ❌ Don't pay again because you haven't heard back.
- ❌ Don't send the same mail through the agent again because one thing in it failed. The rest of it would happen twice.

## What this lesson can't show

- **How a real model reacts to a no or to a late yes.** No run with a real model has been made. The played one goes by certain words.
- **How people decide.** The played owner reads every question. Real ones get tired, and say yes to the twentieth without reading. Ask rarely, and only about what matters.
- **Who is answering.** In the lab there's one owner. In a real system, check who is signed in before you write an answer into the book.
- **Other versions.** All of it is tried on claude-agent-sdk 0.2.205 only. The docs say that going on without a prompt needs Python SDK 0.2.191 or later.

## Going further

This part names four things that the six steps leave open. The ones about the SDK have a test in [`tests/test_sdk_facts.py`](../tests/test_sdk_facts.py).

**Nobody answers.** A call can wait for a long time, but not for ever. The docs say that Claude Code deletes session files after 30 days by default (`cleanupPeriodDays`). Without the file, `resume` fails with "No conversation found". So look for old questions in the book, remind the person, and after a while deny them yourself.

**Yes, but with a change.** A hook can return `updatedInput` next to `"allow"`, and the tool runs with other values. The owner could lower the amount with their yes. The model isn't told: in its own history, the call still has the old value. So let the tool's answer say what was really paid.

**The tool is missing later.** If the server with the tool isn't there when you go on, the call keeps waiting, and the run ends with an error, `tool_deferred_unavailable`. Put the tool back and go on again.

**Copies of a session.** `fork_session=True` copies the open call too. If both copies go on, both run it. `take` protects you here as well, as long as the book is the only way to go on.

## Try next

Each of these builds on your finished code:

1. An agent that may pay 500 dollars by itself can pay 490 dollars ten times. Add up what has been paid today, and ask from the moment the sum is over the limit. Where does the sum have to live?
2. Write `remind(office)`. It lists the questions that are older than three days, and denies the ones that are older than 25. What does the model do with the denial, and who tells the supplier?
3. Let two people approve payments over 10,000 dollars. What does the book have to remember, and what does the gate ask it?
4. Put a small web page in front of the book with FastAPI: a list of open questions, and two buttons. Who may press them, and how do you know?
5. Read the finished code in [`answers/step_6.py`](../src/approvals_that_wait/answers/step_6.py), and [the architecture page](architecture.md) on how the lab plays a week in a few seconds.
