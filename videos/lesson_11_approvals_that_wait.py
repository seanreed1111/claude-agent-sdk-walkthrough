"""The explainer for lesson 11. Run it with Pillow 13 and ffmpeg installed:

    python3 videos/lesson_11_approvals_that_wait.py                 # writes the video and its first picture
    python3 videos/lesson_11_approvals_that_wait.py --stills DIR    # only pictures, to check the layout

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
NAME = "lesson-11-approvals-that-can-take-days"
SDK = "claude-agent-sdk 0.2.205"


def title(c: Canvas, now: float) -> None:
    c.text(WIDTH / 2, 240, "Approvals that can take days", size=TITLE, face="bold", anchor="mm")
    c.text(WIDTH / 2, 380, f"Lesson 11   |   {SDK}", size=SMALL, color=BLUE, anchor="mm")


EVENING = (
    ("Monday, 9:00", "The agent asks: pay 900 dollars?", WHITE, 0.02),
    ("Monday, 9:01", "Your program waits for the answer", AMBER, 0.2),
    ("Monday, 23:00", "The machine restarts", RED, 0.42),
    ("Tuesday, 8:00", "The owner says yes. Nobody is there", GREY, 0.64),
)


def nobody_is_there(c: Canvas, now: float) -> None:
    """The program waits in memory, and the answer comes after a restart."""
    for i, (when, what, color, at) in enumerate(EVENING):
        here = during(now, at, at + 0.1)
        if here <= 0:
            continue
        y = 56 + i * 118
        c.box(120, y, 1040, 98, line=mix(BACKGROUND, color, here))
        c.text(150, y + 49, when, size=SMALL, color=mix(PANEL, GREY, here))
        c.text(450, y + 49, what, size=38, color=mix(PANEL, color, here))


WEEK = (
    ("Laptop", "paid", GREEN),
    ("Desk", "nobody was asked", RED),
    ("Website", "100 times too much", RED),
    ("Printer", "the owner said no", RED),
    ("Insurance", "it was cancelled", RED),
    ("Rent", "paid twice", RED),
)


def damage(c: Canvas, now: float) -> None:
    c.text(150, 52, "The bank has paid for", size=SMALL, face="bold", color=GREY)
    c.text(1130, 52, "What's wrong with it", size=SMALL, face="bold", color=GREY, anchor="rm")
    for i, (what, wrong, color) in enumerate(WEEK):
        y = 124 + i * 72
        c.text(150, y, what, size=38)
        found = during(now, 0.15 + i * 0.1, 0.21 + i * 0.1)
        if found > 0:
            said = "nothing" if color == GREEN else wrong
            c.text(1130, y, said, size=38, color=mix(BACKGROUND, color, found), anchor="rm")


HALVES = (
    ("A yes is good for", GREEN, ("one call", "what the owner has read", "a few days")),
    ("And not for", RED, ("the next payment", "a cancelled invoice", "a second program")),
)


def what_a_yes_covers(c: Canvas, now: float) -> None:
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
    "Put the call on hold, and end the program",
    "Count a yes for one call only",
    "Show the owner what will really happen",
    "When the check breaks, wait",
    "Look again right before you pay",
    "Let only one program pay",
)


def steps(c: Canvas, now: float) -> None:
    c.text(150, 52, "You make it safe in six steps", size=44, face="bold")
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
    ("Stop an agent in the middle of a call", "and go on days later, in another program"),
    ("Say exactly what a yes covers", "and prove that nothing else gets through"),
    ("Name five ways to pay by accident", "and close each of them in code"),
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
    Scene("Your agent asks before it pays. The owner answers the next day.", 5.5, title),
    Scene(
        "If your program waits for the answer in memory, a restart ends it, and the yes is lost.",
        9,
        nobody_is_there,
    ),
    Scene("Keep the question on disk, and it works. But five of these six go wrong.", 9, damage),
    Scene("A yes is for one thing, and it gets old. Your code has to know that.", 7.5, what_a_yes_covers),
    Scene("You write each fix yourself. A free check tells you when it works.", 12, steps),
    Scene("You can use this for anything that needs a person's yes.", 9, abilities),
    Scene("No API key and no cost: the model in this lesson is played by a script.", 6, start),
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Draw the explainer for lesson 11.")
    parser.add_argument("--stills", type=Path, metavar="DIR", help="only write pictures, here")
    stills = parser.parse_args().stills
    if stills is not None:
        write_stills(SCENES, stills)
        return
    write_video(SCENES, HERE / f"{NAME}.mp4")
    SCENES[0].frame(1.0, 1, len(SCENES)).save(HERE / f"{NAME}-poster.png", optimize=True)


if __name__ == "__main__":
    main()
