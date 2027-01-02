"""The explainer for lesson 10. Run it with Pillow 13 and ffmpeg installed:

    python3 videos/lesson_10_tools_that_work.py                 # writes the video and its first picture
    python3 videos/lesson_10_tools_that_work.py --stills DIR    # only pictures, to check the layout

Everything it says is also in the lesson, under "What you'll learn".
"""

from __future__ import annotations

import argparse
from pathlib import Path

from explainer import (
    AMBER,
    BACKGROUND,
    BLUE,
    GREEN,
    GREY,
    PANEL,
    RED,
    SMALL,
    TITLE,
    WHITE,
    WIDTH,
    Canvas,
    Scene,
    during,
    mix,
    write_stills,
    write_video,
)

HERE = Path(__file__).parent
NAME = "lesson-10-tools-the-model-uses-well"
SDK = "claude-agent-sdk 0.2.205"


def title(c: Canvas, now: float) -> None:
    c.text(WIDTH / 2, 240, "Tools the model uses well", size=TITLE, face="bold", anchor="mm")
    c.text(WIDTH / 2, 380, f"Lesson 10   |   {SDK}", size=SMALL, color=BLUE, anchor="mm")


def what_it_sees(c: Canvas, now: float) -> None:
    """The model gets a name, a sentence and the inputs. So it guesses how you write a date."""
    c.text(120, 70, "What the model sees", size=SMALL, face="bold")
    c.text(700, 70, "What happens", size=SMALL, face="bold")
    c.box(120, 110, 460, 380, line=AMBER)
    c.text(148, 160, "create_booking", face="code", size=SMALL, color=AMBER)
    for i, line in enumerate(("room:  string", "day:   string", "start: string", "end:   string")):
        bright = WHITE if i == 1 else GREY
        c.text(148, 236 + i * 60, line, face="code", size=SMALL, color=bright)
    parts = (
        ("You want", "March 4", WHITE, 0.15),
        ("It writes", "03/04/2027", AMBER, 0.35),
        ("You get", "April 3", RED, 0.55),
    )
    for i, (who, what, color, at) in enumerate(parts):
        here = during(now, at, at + 0.1)
        if here > 0:
            y = 110 + i * 132
            c.box(700, y, 460, 116, line=mix(BACKGROUND, color, here))
            c.text(728, y + 32, who, size=SMALL, color=mix(PANEL, GREY, here))
            c.text(728, y + 80, what, face="bold", color=mix(PANEL, color, here))


WISHES = (
    ("Team lunch", "on the wrong day"),
    ("Workshop", "not booked"),
    ("Client call", "the room was taken"),
    ("Planning", "the room was taken"),
    ("Training", "booked twice"),
    ("Photo shoot", "someone else pays"),
)


def damage(c: Canvas, now: float) -> None:
    c.text(150, 52, "The agent says", size=SMALL, face="bold", color=GREY)
    c.text(1130, 52, "The calendar says", size=SMALL, face="bold", color=GREY, anchor="rm")
    for i, (wish, wrong) in enumerate(WISHES):
        y = 124 + i * 72
        said = "not booked. 422" if wish == "Workshop" else "booked"
        c.text(150, y, f"{wish}: {said}", size=38)
        found = during(now, 0.25 + i * 0.09, 0.31 + i * 0.09)
        if found > 0:
            c.text(1130, y, wrong, size=38, color=mix(BACKGROUND, RED, found), anchor="rm")


HALVES = (
    ("Better words help with", BLUE, ("a wrong form", "a useless error", "a very long answer")),
    ("Only code helps with", GREEN, ("comparing times", "asking twice", "who pays")),
)


def words_or_code(c: Canvas, now: float) -> None:
    for i, (what, color, cases) in enumerate(HALVES):
        here = during(now, 0.05 + i * 0.35, 0.15 + i * 0.35)
        if here <= 0:
            continue
        x = 120 + i * 540
        c.box(x, 70, 500, 410, line=mix(BACKGROUND, color, here))
        c.text(x + 32, 130, what, size=40, face="bold", color=mix(PANEL, color, here))
        for k, case in enumerate(cases):
            c.text(x + 32, 225 + k * 85, case, size=38, color=mix(PANEL, WHITE, here))


STEPS = (
    "Say what each input is",
    "Write errors that say what to do next",
    "Keep the answers short",
    "Build one tool for the whole question",
    "Make it safe to ask twice",
    "Decide in code who pays",
)


def steps(c: Canvas, now: float) -> None:
    c.text(150, 52, "You fix the tools in six steps", size=44, face="bold")
    for i, step in enumerate(STEPS):
        start = 0.06 + i * 0.12
        arrived = during(now, start, start + 0.06)
        if arrived <= 0:
            continue
        y = 130 + i * 70
        c.text(150, y, f"{i + 1}", size=40, face="bold", color=mix(BACKGROUND, BLUE, arrived))
        c.text(210, y, step, size=40, color=mix(BACKGROUND, WHITE, arrived))
        if during(now, start + 0.07, start + 0.08) >= 1:
            c.tick(1090, y)


ABILITIES = (
    ("See your tools as the model does", "and find out what's missing"),
    ("Turn a wrong call into a right one", "without touching the prompt"),
    ("Know what words can't fix", "and write code for it"),
)


def abilities(c: Canvas, now: float) -> None:
    c.text(150, 62, "By the end, you can", size=44, face="bold")
    for i, (what, more) in enumerate(ABILITIES):
        arrived = during(now, 0.06 + i * 0.2, 0.14 + i * 0.2)
        if arrived <= 0:
            continue
        y = 160 + i * 130
        if arrived >= 1:
            c.tick(150, y)
        c.text(220, y, what, size=42, face="bold", color=mix(BACKGROUND, WHITE, arrived))
        c.text(220, y + 52, more, size=36, color=mix(BACKGROUND, GREY, arrived))


def start(c: Canvas, now: float) -> None:
    c.text(WIDTH / 2, 150, "Start here", size=60, face="bold", anchor="mm")
    c.box(330, 220, 620, 100, line=BLUE)
    c.text(WIDTH / 2, 270, "uv run lesson start", size=44, face="code", color=BLUE, anchor="mm")
    c.text(WIDTH / 2, 420, f"Made for {SDK}", size=SMALL, color=GREY, anchor="mm")


SCENES = (
    Scene("An agent can have tools that all work, and still book the wrong room.", 5.5, title),
    Scene(
        "The model never sees your code. It gets a name and some inputs, and guesses the rest.",
        9,
        what_it_sees,
    ),
    Scene("Six of seven wishes go wrong. The agent reports one problem.", 9, damage),
    Scene("Better words fix some of it. The rest needs code.", 7.5, words_or_code),
    Scene("You write each fix yourself. A free check tells you when it works.", 12, steps),
    Scene("You can use this on any agent with tools of your own.", 9, abilities),
    Scene("No API key and no cost: the model in this lesson is played by a script.", 6, start),
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Draw the explainer for lesson 10.")
    parser.add_argument("--stills", type=Path, metavar="DIR", help="only write pictures, here")
    stills = parser.parse_args().stills
    if stills is not None:
        write_stills(SCENES, stills)
        return
    write_video(SCENES, HERE / f"{NAME}.mp4")
    SCENES[0].frame(1.0, 1, len(SCENES)).save(HERE / f"{NAME}-poster.png", optimize=True)


if __name__ == "__main__":
    main()
