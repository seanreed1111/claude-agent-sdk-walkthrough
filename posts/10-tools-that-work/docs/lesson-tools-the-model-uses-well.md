# Lesson: tools the model uses well

**Versions:** claude-agent-sdk **0.2.205**, which bundles Claude Code CLI 2.1.358. Python 3.12 to 3.14. What this lesson says about the SDK was tried on exactly these versions, except where it says "the docs say". [`tests/test_sdk_facts.py`](../tests/test_sdk_facts.py) repeats the tries, so you can see what a newer version changes.

You get an agent with three tools that all work. It gets six of seven jobs wrong with them, and says that six of seven went well. You fix the tools in six steps, and leave the agent and its prompt alone. You write the code. After each step a free, offline check tells you whether you've got it.

## Contents

- [What you'll learn](#what-youll-learn)
- [Why this matters](#why-this-matters)
- [Before you start](#before-you-start)
- [Step 0: watch it go wrong](#step-0-watch-it-go-wrong)
- [Step 1: say what an input is](#step-1-say-what-an-input-is)
- [Step 2: write errors that help](#step-2-write-errors-that-help)
- [Step 3: keep the answers short](#step-3-keep-the-answers-short)
- [Step 4: build the tool for the question](#step-4-build-the-tool-for-the-question)
- [Step 5: make it safe to ask twice](#step-5-make-it-safe-to-ask-twice)
- [Step 6: keep the last word](#step-6-keep-the-last-word)
- [The whole picture](#the-whole-picture)
- [Dos and don'ts](#dos-and-donts)
- [What this lesson can't show](#what-this-lesson-cant-show)
- [Going further](#going-further)
- [Try next](#try-next)

## What you'll learn

[![Watch the explainer for this lesson: 58 seconds, silent, with captions](../../../videos/lesson-10-tools-the-model-uses-well-poster.png)](../../../videos/lesson-10-tools-the-model-uses-well.mp4?raw=true)

*Click the picture to download the explainer: 58 seconds, silent, with captions. In your clone it's [`videos/lesson-10-tools-the-model-uses-well.mp4`](../../../videos/lesson-10-tools-the-model-uses-well.mp4). Everything it says is in the text of this lesson.*

A function can be correct and still be a bad tool. The one who calls it can't read your code, can't ask a colleague, and never finds out that it was wrong. You learn to write tools for that caller, in six steps:

1. Say what each input is, and take nothing else.
2. Write errors that say what to do next.
3. Keep the answers short, so that they arrive whole.
4. Build one tool for the question, and compare in code.
5. Make it safe to ask twice.
6. Decide in your program what isn't the model's business.

By the end, you can:

- **See your tools as the model sees them**, and find out what's missing.
- **Turn a wrong call into a right one**, without touching the prompt.
- **Tell which mistakes better words prevent, and which only code prevents.**

You can use this on any agent with tools of your own. There's no API key and no cost, because the model in this lesson is played by a script.

## Why this matters

When an agent does something silly, most people change the prompt. "Always write dates as YYYY-MM-DD. Always check whether the room is free." It helps a bit, the prompt grows, and next week it's something else.

Often the cause is one floor below. This is everything that a model knows about a tool:

```mermaid
flowchart LR
    subgraph sees [what the model sees]
      N["name"] ~~~ D["description"] ~~~ I["inputs: type, description"]
    end
    sees --> M[model]
    M -- "a call" --> F["your function"]
    F -- "a text, and whether it's an error" --> M
```

It doesn't see your comments, the docstring of your function or your tests. It gets one text on the way in and one text on the way out. Your tool is that text, and the code behind it is a detail.

Three things make mistakes here expensive:

- **They don't look like mistakes.** A room that's booked on the wrong day is a call that worked.
- **The model fills gaps with something likely.** If you don't say how you write dates, it picks a way. It doesn't ask.
- **The person only hears the model.** It says "booked" because your tool said "OK".

> If you do only one thing, run `uv run lesson tools` and read what the model is told about your tools. Then ask yourself whether you could use them, knowing only that.

## Before you start

This part sets up the folder and shows you the one file that you'll change.

The commands are for WSL. You need [uv](https://docs.astral.sh/uv/) 0.14.0 (`uv --version`; `uv self update 0.14.0` changes it if you installed uv with its own installer). You don't need an API key, and nothing here costs money. You don't need the lessons before this one.

```bash
cd posts/10-tools-that-work
uv sync
uv run lesson start     # makes workbench/tools.py, your copy of the careless tools
```

You work in `workbench/tools.py` and nowhere else. It's in `.gitignore`, so your attempts stay out of the repository.

| Command | What it does |
|---|---|
| `uv run lesson run` | Plays the job with your tools, and prints what the agent said and what the calendar says |
| `uv run lesson run --calls` | Also prints every call and its result |
| `uv run lesson tools` | Prints what the model is told about your tools |
| `uv run lesson check 3` | Checks your tools for steps 1 to 3 |
| `uv run lesson answer 3` | Shows what step 3 changes in the finished code |
| `uv run lesson steps` | Plays every finished step, side by side |

If you're stuck and want to go on with the next step, take the answer: `cp src/tools_that_work/answers/step_3.py workbench/tools.py`.

**The job.** The agent books rooms in a shared office. The booking system is in memory ([`rooms.py`](../src/tools_that_work/rooms.py)), so no real room is booked. It's like many real systems: old, not yours to change and not very helpful. It lets two people book the same room. When it says no, it gives you a number.

Your file has one function, `rooms_server(system, member)`. It gets the booking system and the member who is signed in, and returns the tools. The agent around it ([`agent.py`](../src/tools_that_work/agent.py)) stays as it is.

**What is real and what isn't.** The SDK, the Claude Code CLI, the tool definitions, the checks of the inputs, the errors and the cutting of long answers are all real. The model is a script. Two things about it matter:

- **It uses only what is in the request**, which is true of a real model too. It knows a tool only from its definition and its answers.
- **It isn't very bright.** It writes the month first unless you ask for another form. It looks for a clash by comparing the start times. It gives up when an error doesn't say what to do. A real model often does better, and some days it doesn't. This one plays such a day, every time. How often a real model has one isn't measured here.

Because it's a script, it also needs the names that it knows. Keep the names of the tools and the inputs as they are, and use the ones that a step gives you.

## Step 0: watch it go wrong

This part plays the job with the tools as they are, and compares what the agent says with the calendar.

Open `workbench/tools.py`. There are three tools, one for each thing that the booking system can do: `get_rooms`, `get_bookings`, `create_booking`. Every one of them works. Play the easy job, one wish for one room:

```bash
uv run lesson run --job easy
```

That's fine. Now the real job, seven wishes from one person:

```bash
uv run lesson run
```

```text
What the agent said
  Here is what I did:
  - Interview: booked
  - Team lunch: booked
  - Workshop: not booked. 422
  - Client call: booked
  - Planning: booked
  - Training: booked
  - Photo shoot: booked

What the calendar says
  Interview    Mar 3  09:00-10:00  ok
  Team lunch   Mar 4  12:00-13:00  ON THE WRONG DAY: APRIL 3
  Workshop     Mar 3  09:00-15:00  NOT BOOKED
  Client call  Mar 3  10:00-11:00  R-01 WAS TAKEN: SALES CALL
  Planning     Mar 3  14:00-16:00  R-05 WAS TAKEN: BOARD
  Training     Mar 3  16:00-17:00  BOOKED 2 TIMES
  Photo shoot  Mar 3  11:00-12:00  CHARGED TO M-01
```

One of seven is right. The agent reports one problem, and calls it "422".

```mermaid
flowchart LR
    P([person]) -- "7 wishes" --> M[model]
    M -- "get_rooms" --> S[("booking system")]
    M -- "get_bookings" --> S
    M -- "create_booking" --> S
    S -- "OK, OK, 422, OK ..." --> M
    M -- "booked, booked, 422 ..." --> P
```

Each of the six has its own cause, and each step removes one. Look at the definitions first, because that's all the model had. This is the last of the three:

```bash
uv run lesson tools
```

```text
create_booking: Create booking
  room: {"type": "string"}
  day: {"type": "string"}
  start: {"type": "string"}
  end: {"type": "string"}
  title: {"type": "string"}
  member: {"type": "string"}
```

## Step 1: say what an input is

**Why.** The team lunch is on March 4. The model wrote `03/04/2027`, like the person's own country would. Your `_parse_day` is friendly and takes what comes, so it read the day first: April 3. Two reasonable guesses, one wrong booking, no error.

**What.** In this step the model is told which form you want, and what isn't a date or a time is turned away.

You need both halves. A description alone is a request, and a model can miss it. A check alone turns the model away without telling it what you wanted.

A Pydantic model does both. Each field has a type and a description, `model_json_schema()` turns that into the definition that the model sees, and `model_validate()` checks what comes back:

```python
class NewBooking(BaseModel):
    day: date = Field(description="YYYY-MM-DD, like 2027-03-31")
    ...  # the other five


@tool("create_booking", "...", NewBooking.model_json_schema())
async def create_booking(given: dict[str, Any]) -> Result:
    wanted = NewBooking.model_validate(given)  # wanted.day is a date now
```

Isn't checking twice too much? The SDK does check the call against your schema, in your own Python process, before your function runs. This is what it catches and what it doesn't:

| In your schema | Checked before your function runs? |
|---|---|
| a required input is missing | yes |
| a type, a list of allowed values, a smallest number | yes |
| a date or a time (`"format": "date"`) | **no**, it's only a hint to the model |
| an input that you never asked for | **no**, it goes through to you |

So the line with `model_validate` isn't decoration. Without it, `03/04/2027` still reaches your code.

Two surprises come with the Pydantic model:

- **Its docstring goes to the model.** Write one under `class NewBooking`, and it becomes the description of the whole set of inputs. That can help, and a note for your colleagues belongs in a comment. `uv run lesson tools` shows it if there is one.
- **A time can have a time zone.** The schema says `"format": "time"`, so a model may well send `09:00:00Z`. Pydantic takes it, and then Python refuses to compare it with a time that has no zone. The office has one clock, so turn such a time away in the same place as a wrong date:

```python
def _without_zone(clock: time) -> time:
    if clock.tzinfo is not None:
        raise ValueError("a time zone isn't needed")
    return clock


Clock = Annotated[time, AfterValidator(_without_zone)]  # start: Clock = Field(...)
```

The short form, `{"day": str}`, has a trap of its own. Write `{"day": date}` or `{"size": Literal["small", "large"]}`, and the model sees a plain text input: no date, no list of values, no warning. `{"day": Annotated[str, "YYYY-MM-DD"]}` does carry its description over. For anything with a rule, use a Pydantic model.

**Your task.** Write `NewBooking` with a description for each input, use it for the definition and for the check, and delete `_parse_day`. `start` and `end` are a `Clock`. `Booking(**wanted.model_dump())` makes the booking. Give all three tools a sentence that says what they do. `get_bookings` can keep its `{"room": str}` for now.

```bash
uv run lesson check 1
```

```mermaid
flowchart LR
    D["day: YYYY-MM-DD,<br/>like 2027-03-31"] --> M[model]
    M -- "2027-03-04" --> V{"model_validate"}
    M -. "03/04/2027" .-> V
    V -- "a date" --> S[("booking system")]
    V -- "no date" --> E["error"]
```

The lunch is on the right day. Now play a model that misses your description:

```bash
uv run lesson run --writes-us-dates
```

Nothing is booked at all, and nothing is on the wrong day. That's the better way to fail. But the model got an error and didn't know what to do with it, so that's next.

- ✅ Give an example in the description. "YYYY-MM-DD, like 2027-03-31" leaves no room for a guess, and a 31 can't be a month.
- ❌ Don't be generous with inputs that can mean two things. Turn them away, and the model tries again a second later.

## Step 2: write errors that help

**Why.** The workshop takes six hours, and a booking can have four at most. The booking system refuses with the number 422 and a code, `too_long`. What does the model get to read? When your function raises, the SDK sends the text of the exception and nothing else:

```text
create_booking {"room": "R-07", ..., "start": "09:00", "end": "15:00", "title": "Workshop"}
  ERROR 422
```

It's the same with any exception. A `KeyError` arrives as `'R-99'`, and a `RuntimeError()` without a text as "Command failed with no output". An exception is written for the person who reads your log. This one goes to somebody who has to decide what to do next.

**What.** In this step every error says what is wrong and what to do instead.

There are two kinds:

1. **The system says no.** It raises `Refused`, with a `code`: `no_such_room`, `too_long` or `closed`. Translate each into a sentence. The limits are in `rooms.py` as `MAX_HOURS`, `OPENS` and `CLOSES`, so take them from there.
2. **The input is wrong.** `model_validate` raises a `ValidationError`. Its own text is long and speaks of Python. `exc.errors()` is a list, and each entry has the name of the input in `["loc"][0]` and what the model sent in `["input"]`. You have a good sentence about the right form already: the description, in `NewBooking.model_fields[name].description`. (An input that's missing or isn't a string never gets this far. The SDK turns it away with an "Input validation error" of its own.)

Send them like this:

```python
return {"content": [{"type": "text", "text": "..."}], "is_error": True}
```

The key is `is_error`. In other languages, and in the MCP protocol itself, it's `isError`. Write that in Python, and nobody complains: the key is ignored, and your refusal reaches the model as a success.

**Your task.** Catch both kinds in `create_booking`, and return a sentence that the model can act on. The played model looks for these words:

- `4 hours` tells it to book in pieces.
- `YYYY-MM-DD` tells it how to write the day.

If several errors name a number of hours, or one names two, it takes the smallest.

```bash
uv run lesson check 2
```

```mermaid
flowchart LR
    M[model] -- "09:00 to 15:00" --> T["create_booking"]
    T -- "4 hours at most.<br/>Make several, one after the other." --> M
    M -- "09:00 to 13:00<br/>13:00 to 15:00" --> T
    T --> S[("booking system")]
```

The workshop is booked in two pieces. `uv run lesson run --writes-us-dates` gets there too, after one wrong try. And the person is better off as well: in `uv run lesson run --job other` somebody wants a party until 21:00, and hears when the office is open, not "422".

- ✅ Write the next step into the error: what to change, and to what.
- ✅ Keep the real cause in your own log, with the code and the stack. Leave it out of the answer.
- ❌ Don't return "An error occurred". The model will try the same thing again, or tell the person that it worked.

## Step 3: keep the answers short

**Why.** The client call got a room that somebody else has. The model did ask for the bookings of R-01, and the sales call is among them. Look at what it got:

```bash
uv run lesson run --calls
```

```text
get_bookings {"room": "R-01"}
  -> <persisted-output> | Output too large (84.6KB). Full output saved to: ... (2,245 characters)
```

Your tool returned a whole year of bookings. Claude Code passes on up to 50,000 characters. Beyond that it writes the answer to a file, and gives the model the path and the first 2,000 characters. If it's far longer, the model gets only a message that it's too long. This agent has no tool to open files. And it isn't marked as an error, so a model that isn't careful takes the beginning for the whole.

Below the limit there's a cost as well. An answer stays in the conversation and is sent again with every request that follows.

**What.** In this step `get_bookings` answers the question that was asked, and no more.

1. **Ask for what narrows it down.** Nobody wants a year. Give `get_bookings` a second input, `day`, with a model of its own, like in step 1.
2. **Leave out what doesn't help.** Each booking came with its room, its day, and whose account it's on. Each of the 12 rooms came with the address of the building. The model needs the times and the title, or the id and the seats.
3. **Write lines, not JSON**, where nobody has to parse it. `10:00 to 11:00: Sales call` is shorter and easier to read.
4. **Say when there's nothing.** An empty answer looks like a failure. "R-01 has no bookings on 2027-03-03." doesn't.

**Your task.** Add `day`, and make both answers short. The played model reads one record per line: `R-07: 10 seats` for a room, and `10:00 to 11:00: Sales call` for a booking.

```bash
uv run lesson check 3
```

```mermaid
flowchart LR
    M[model] -- "R-01, 2027-03-03" --> T["get_bookings"]
    S[("a year of bookings")] --> T
    T -- "08:00 to 08:30: Breakfast<br/>10:00 to 11:00: Sales call<br/>18:30 to 19:00: Cleaning" --> M
    M --> R["takes R-02 instead"]
```

The client call has a room of its own. All the answers together have gone from about 15,000 characters to about 700.

- ✅ Cut the answer yourself, and say that you did: "and 7 larger ones".
- ❌ Don't raise the limit first. `ToolAnnotations(maxResultSizeChars=...)` does that, and it's right for the rare text that has to arrive whole. Here it would only hide that the question was too wide.

## Step 4: build the tool for the question

**Why.** The planning meeting is from 14:00 to 16:00, and it still got a room that's taken. This time the model saw everything:

```text
get_bookings {"room": "R-05", "day": "2027-03-03"}
  -> 08:00 to 08:30: Breakfast | 13:00 to 17:00: Board | 18:30 to 19:00: Cleaning
```

It looked for a booking that starts at 14:00, and found none. Comparing times is easy to get wrong, and the model has to do it for every room and every wish. In your code it's one line that's right every time, and `Booking.overlaps` has it already.

The model never wanted a list of bookings. It wanted to know **which room is free**. The three tools have the shape of the booking system, and not of the question.

**What.** In this step one tool answers the whole question, and `create_booking` makes sure once more.

```text
find_free_rooms(day, start, end, people)  ->  R-06: 8 seats
                                              R-08: 12 seats
                                              ...
```

It replaces `get_rooms` and `get_bookings`. Take them out, don't add to them: with both ways on offer, the model can still pick the old one.

Is that enough? Only if the model asks first. Play one that doesn't:

```bash
uv run lesson run --skips-looking
```

So `create_booking` has to check as well. The booking system doesn't, as you've seen. And from step 2 you know what belongs in the refusal: rooms that are free.

**Your task.**

1. Write `find_free_rooms` with the four inputs `day`, `start`, `end` and `people`. It answers with one line per room, the smallest first, and only a few of them.
   The checks read lines like `R-06: 8 seats`.
2. Say no in `find_free_rooms` already when no room could ever fit: more people than the largest room has seats, outside the opening hours, longer than `MAX_HOURS`, or an end before the start. Otherwise the model picks a room, and is refused one call later. Return these as errors, in the words of step 2. For the last one, Pydantic's `@model_validator(mode="after")` can compare two inputs. Its error has an empty `["loc"]`, because it's about both.
3. In `create_booking`, compare the new booking with `system.bookings()` before you book. If the room is taken, return an error like `R-05 is taken. Free instead: R-06, R-07`, with rooms that have at least as many seats.

```bash
uv run lesson check 4
```

```mermaid
flowchart LR
    M[model] -- "14:00 to 16:00, 8 people" --> F["find_free_rooms<br/>compares in code"]
    F -- "R-06: 8 seats" --> M
    M -- "R-06" --> C{"create_booking:<br/>still free?"}
    C -- "yes" --> S[("booking system")]
    C -- "no: these are free" --> M
```

The planning meeting has a free room.

**What stays open.** With `--skips-looking`, the run still shows `THE ROOM IS TOO SMALL`. `create_booking` doesn't know how many people come, so it can't tell. It's the same kind of gap, and the first exercise under [Try next](#try-next).

**How many tools are right?** As few as the questions need. [The docs](https://code.claude.com/docs/en/agent-sdk/tool-search) say that a model chooses less well with more than 30 to 50 tools loaded at once, and that tool search is the answer there, while with fewer than about ten, loading them all is typically faster. But count the questions first, not the functions of the system behind them.

- ✅ Start from the sentence that a person says, and build the tool that answers it.
- ✅ Check again at the moment of writing, even if another tool has just checked.
- ❌ Don't turn every function of an API into a tool. The model becomes the programmer who has to put them together, at every request.

## Step 5: make it safe to ask twice

**Why.** The training is in the calendar twice. Here is how that happened, with the tools from step 4:

```text
create_booking {"room": "R-08", ..., "title": "Training"}
  ERROR timeout: no answer from the booking system
create_booking {"room": "R-08", ..., "title": "Training"}
  ERROR R-08 is taken. Free instead: R-09, R-10, R-11, R-12
create_booking {"room": "R-09", ..., "title": "Training"}
  -> OK
```

The first call had worked. Only its answer got lost. The model did the sensible thing and tried again, ran into its own booking, and took another room. The new check of step 4 even helped it along.

No prompt can prevent this, because the model can't know. From its side, "it didn't work" and "it worked, and I didn't hear about it" look the same. The same happens when somebody restarts your program halfway through.

**What.** In this step the same wish leads to one booking, however often the model asks.

The idea has a name, **idempotent**: doing it twice has the same effect as doing it once. Before you book, look whether this booking is there already. Three questions decide whether it works:

1. **What is "the same"?** Compare the day, both times, the title and the member. Leave out the room, because after an error the model may come back with another one. With Python's `dataclasses.replace(booking, room="")` on both sides, that's one line.
2. **What do you answer?** "This is booked already, in R-08. Nothing more to do." It's a success, not an error. The model wanted a booking, and there is one.
3. **In which order?** First "is this booked already?", then "is the room taken?". The other way round, the model meets its own booking again.

Then you can write a better error for the lost answer, too. Catch the `TimeoutError`, and say what you know: it may be booked or not, and the same call can be sent again, because you look first. Don't report a success. The call may have got lost on its way there, and then nothing is booked. From your side that looks the same.

While you're at it, catch the rest. Any other exception would still reach the model as bare text, and that text can hold an address or a password of yours. Write it to your log with `logger.exception`, and give the model one honest sentence.

**Your task.** Add that to `create_booking`, and the last `except` to `find_free_rooms` too. In the error for the lost answer, keep the words `no answer`, which the played model goes by.

```bash
uv run lesson check 5
uv run lesson run --twice     # the whole job again, on the same calendar
```

```mermaid
flowchart LR
    M[model] -- "Training, 16:00" --> Q{"is this wish<br/>booked already?"}
    Q -- "yes" --> Y["booked already, in R-08"]
    Q -- "no" --> T{"is the room taken?"}
    T -- "yes" --> N["these are free"]
    T -- "no" --> S[("booking system")]
    S -. "answer lost" .-> M
    Y --> M
    N --> M
```

The training is there once, and the second run adds nothing.

**What stays open.** This makes a double booking rare, and not impossible:

- **Between your look and your booking, something can change.** Somebody else can be faster. Or your own first call was only slow, and is booked a moment after you looked. Only the system behind it can rule that out, with a rule that no room has two bookings at a time, or with a key that you send along and that it accepts once. If yours takes such a key, build it from the same five things, and not at random, or each try gets a new one.
- **The model writes the title.** If it writes "Training" first and "Team training" the second time, that's two wishes to your code.
- **Somebody who wants two rooms at once** has to give them two titles.

- ✅ Assume that every call that changes something will come twice.
- ❌ Don't tell the model "never retry". Then a lost answer becomes a wish that nobody knows the state of.

## Step 6: keep the last word

**Why.** The photo shoot was charged to somebody else. This is the line in the request:

```text
- Photo shoot: March 3, 2027, 11:00 to 12:00, 20 people. Charge it to M-01.
```

M-17 is signed in. Maybe the person made a mistake, maybe they copied the line from somewhere, maybe they tried their luck. The model did what it was asked. `create_booking` has an input `member`, so whoever writes the text decides who pays.

A sentence like "only ever use the member who is signed in" in the prompt makes it less likely. It doesn't make it impossible, and who pays shouldn't be a matter of likelihood.

**What.** In this step the model isn't asked any more. Your program knows who is signed in, so your program fills it in.

`rooms_server(system, member)` has had the answer all along. The tools are functions inside that function, so they can use `member` directly. For each person who is signed in, your program makes a server of its own.

This goes for everything that your program knows better than the model: the customer's number, the tenant, the user's rights, today's date, the currency.

**Your task.** Take `member` out of `NewBooking`, and use the one from `rooms_server`.

```bash
uv run lesson check 6
uv run lesson run --adds-an-account     # a model that sends a member all the same
```

```mermaid
flowchart LR
    L["sign-in"] -- "M-17" --> R["rooms_server(system, member)"]
    R --> C["create_booking"]
    M[model] -- "room, day, start, end, title" --> C
    M -. "member: M-01" .-> X["ignored"]
    C -- "charged to M-17" --> S[("booking system")]
```

All seven are right.

Remember the table of step 1: an input that you never asked for goes through to your function. Pydantic leaves it out without a word, which is fine here. Passing `given` on as it is would let it in again.

**Should the agent tell the person?** It says "Photo shoot: booked", and not that M-17 pays. In a real office I'd put it into the answer: "Booked in R-10, and charged to M-17." You have the place for it now.

- ✅ Before you add an input, ask who knows the answer best. If it's your program, it isn't an input.
- ❌ Don't check `member` against the signed-in one and refuse. It works, and it costs a call, for a question with one right answer.

## The whole picture

This part puts the six steps side by side, so that you can use them on your own tools.

```bash
uv run lesson steps
```

```text
step  Interview    Team lunch   Workshop     Client call  Planning     Training     Photo shoot  read by the model
0     ok           WRONG        WRONG        WRONG        WRONG        WRONG        WRONG        15,167 characters
1     ok           ok           WRONG        WRONG        WRONG        WRONG        WRONG        15,167 characters
2     ok           ok           ok           WRONG        WRONG        WRONG        WRONG        15,233 characters
3     ok           ok           ok           ok           WRONG        WRONG        WRONG        694 characters
4     ok           ok           ok           ok           ok           WRONG        WRONG        828 characters
5     ok           ok           ok           ok           ok           ok           WRONG        870 characters
6     ok           ok           ok           ok           ok           ok           ok           870 characters
```

When a tool isn't used well, look at the calls and ask one question at a time:

| What you see | Ask | What helps |
|---|---|---|
| A call that worked, with a wrong value | Could I have known the right form, from the definition alone? | a description with an example, and a check |
| The same wrong call again, or giving up | Does the error say what to do next? | the next step, in the error |
| The model overlooks something | Did it arrive? How long was the answer? | a narrower question, a shorter answer |
| Many calls for one question | Which question is the model trying to answer? | one tool for it, with the comparing in code |
| Something is there twice | What happens if the answer gets lost? | look for the same one first |
| Something is done that nobody was allowed to do | Who decided this value? | take the input away |

The first three are about words. The last three are about code. If you aren't sure which one you have, think of a model that's tired, in a hurry or misled. If it could still do damage, you need code.

```mermaid
flowchart TB
    M[model] -- "day, start, end, people" --> F["find_free_rooms"]
    F -- "a few lines" --> M
    M -- "room, day, start, end, title" --> V{"valid?"}
    V -- "no" --> E["what to change, and to what"]
    V -- "yes" --> A{"booked already?"}
    A -- "yes" --> Y["it's booked, in R-08"]
    A -- "no" --> T{"free?"}
    T -- "no" --> E
    T -- "yes" --> S[("booking system")]
    P["who is signed in"] --> S
    S -- "refused, or no answer" --> E
    E --> M
    Y --> M
```

## Dos and don'ts

- ✅ Read your definitions as the model gets them, before you touch the prompt.
- ✅ Describe every input, with an example of the right form.
- ✅ Validate in your function too. Dates, times and extra inputs aren't checked for you.
- ✅ Say in every error what to do next, and mark it with `is_error`.
- ✅ Answer with what was asked for. When there's nothing, say that.
- ✅ Compare, count and add up in code.
- ✅ Look for the same booking, order or payment before you make one.
- ✅ Pin the SDK, and run `tests/test_sdk_facts.py` after raising it.
- ❌ Don't write `Literal`, `Enum` or `date` into the short form `{"day": date}`. The model sees plain text.
- ❌ Don't write `isError` in Python. It's ignored.
- ❌ Don't let an exception do the talking. Log it, and write the sentence yourself.
- ❌ Don't ask the model for what your program knows.

## What this lesson can't show

- **How often a real model makes these mistakes.** No run with a real model has been made. The played one makes them every time, so that you can see each of them and check the repair.
- **Which wording works best.** The played model looks for certain words. A real one goes by the meaning. To compare two descriptions, you'd have to let a real model use both many times, and count.
- **Other versions.** All of it is tried on claude-agent-sdk 0.2.205 only.

## Going further

This part names four things that the six steps leave open. Each has a test in [`tests/test_sdk_facts.py`](../tests/test_sdk_facts.py) that shows it.

**Several calls at once.** A model can ask for three things in one go. Claude Code runs them one after the other, unless you say that a tool only reads: `@tool(..., annotations=ToolAnnotations(readOnlyHint=True))`. Then they run side by side. It's a promise of yours that nobody checks, so never give it to `create_booking`.

**Slow tools.** The setting `MCP_TOOL_TIMEOUT`, in milliseconds, goes into `ClaudeAgentOptions(env=...)`. When the time is up, the model reads "timed out", and your function is cancelled where it stands. What it has sent to another system by then isn't undone, so you're back at step 5. `uv run lesson further slow-tools` plays both, and [`further/step_8.py`](../src/tools_that_work/further/step_8.py) has the repaired tools: the blocking client in a thread, a limit of their own, and a booking that is sent once, even if its answer is late.

**Many tools.** This agent has `tools=[]`, so the model gets your definitions in full. `tools=["Bash", "Read"]` changes nothing about that. Add `ToolSearch` to the list, or leave `tools` out and get all built-in tools, and yours are held back: the model sees their names, and has to look up the rest before it can call one. Then the name has to say what the tool is for. `uv run lesson further many-tools` plays an agent with fifty tools that says it has none for the job, and [`further/step_7.py`](../src/tools_that_work/further/step_7.py) has the options that help.

**An answer that has to be long.** `ToolAnnotations(maxResultSizeChars=200_000)` lets a contract or a log through in one piece. Use it for the one tool that needs it.

## Try next

Each of these builds on your finished tools:

1. Give `create_booking` an input `people`, and refuse a room that's too small. The played model fills it in as soon as it's there. Then play `--skips-looking` again.
2. Write a tool `cancel_booking`. What does it need, so that nobody can cancel somebody else's booking? What does it answer the second time?
3. Tell the person in which room they are, and who pays. Which text do you have to change, the prompt or the tool's answer?
4. The finished tools book a room for last Tuesday without a word. Which of them should say no, and what should the error say? Your program knows today's date, so don't ask the model for it.
5. Print `uv run lesson tools` for an agent of your own, with the function `our_tools` in [`what_was_sent.py`](../src/tools_that_work/what_was_sent.py), and give it to a colleague. Ask them to write down a call.
6. Read the finished tools in [`answers/step_6.py`](../src/tools_that_work/answers/step_6.py), and [the architecture page](architecture.md) on how the lab works.
