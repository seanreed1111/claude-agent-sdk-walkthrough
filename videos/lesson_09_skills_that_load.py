"""The explainer for lesson 9. Run it with Pillow 13 and ffmpeg installed:

    python3 videos/lesson_09_skills_that_load.py                 # writes the video and its first picture
    python3 videos/lesson_09_skills_that_load.py --stills DIR    # only pictures, to check the layout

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
    LINE,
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
NAME = "lesson-09-skills-that-really-load"
SDK = "claude-agent-sdk 0.2.205"
RULES = ("too late: a voucher", "too expensive: a person", "in time: a refund")


def title(c: Canvas, now: float) -> None:
    c.text(WIDTH / 2, 240, "Skills that really load", size=TITLE, face="bold", anchor="mm")
    c.text(WIDTH / 2, 380, f"Lesson 9   |   {SDK}", size=SMALL, color=BLUE, anchor="mm")


def one_line(c: Canvas, now: float) -> None:
    """A skill is a file. The model sees one line of it, and the text only when it opens it."""
    c.text(120, 70, "Your skill", size=SMALL, face="bold")
    c.text(700, 70, "What the model sees", size=SMALL, face="bold")
    c.box(120, 110, 460, 380, line=AMBER)
    c.text(148, 160, "refund-rules", face="code", size=SMALL, color=AMBER)
    c.text(148, 212, "one line: what it's for", size=SMALL)
    for i, rule in enumerate(RULES):
        c.text(148, 300 + i * 58, rule, size=SMALL, color=GREY)
    line, opened = during(now, 0.2, 0.3), during(now, 0.6, 0.72)
    if line > 0:
        c.box(700, 110, 460, 130, line=mix(BACKGROUND, AMBER, line))
        c.text(728, 148, "refund-rules", face="code", size=SMALL, color=mix(PANEL, AMBER, line))
        c.text(728, 200, "one line: what it's for", size=SMALL, color=mix(PANEL, WHITE, line))
    if opened > 0:
        color = mix(BACKGROUND, GREEN, opened)
        c.box(700, 270, 460, 220, line=color)
        c.text(728, 304, "opened", size=SMALL, face="bold", color=color)
        for i, rule in enumerate(RULES):
            c.text(728, 358 + i * 48, rule, size=SMALL, color=mix(PANEL, WHITE, opened))


LINKS = (
    ("found by your program", "skill not found"),
    ("offered to the model", "not in its list"),
    ("opened by the model", "no reason to open it"),
    ("its files can be read", "no permission"),
)


def chain(c: Canvas, now: float) -> None:
    c.text(150, 62, "For each skill, four things have to go right", size=44, face="bold")
    for i, (right, wrong) in enumerate(LINKS):
        arrived = during(now, 0.04 + i * 0.1, 0.1 + i * 0.1)
        broken = during(now, 0.55 + i * 0.08, 0.6 + i * 0.08)
        if arrived <= 0:
            continue
        y = 150 + i * 92
        c.text(150, y, right, size=40, color=mix(BACKGROUND, mix(WHITE, GREY, broken), arrived))
        if broken > 0:
            color = mix(BACKGROUND, RED, broken)
            c.text(1130, y, wrong, size=36, color=color, anchor="rm")


TICKETS = (("kettle, after 63 days", "80 USD"), ("armchair, too expensive", "250 USD"))


def damage(c: Canvas, now: float) -> None:
    for i, (what, amount) in enumerate(TICKETS):
        y = 130 + i * 90
        paid = during(now, 0.12 + i * 0.16, 0.22 + i * 0.16)
        c.box(250, y - 36, 780, 72, line=mix(LINE, RED, paid))
        c.text(278, y, what, size=SMALL)
        if paid > 0:
            words = f"paid {amount}"
            c.text(
                1005, y, words, size=SMALL, face="bold", color=mix(PANEL, RED, paid), anchor="rm"
            )
    done = during(now, 0.5, 0.6)
    if done > 0:
        color = mix(BACKGROUND, GREEN, done)
        c.box(250, 330, 780, 150, line=color, fill=BACKGROUND)
        c.text(278, 372, "The agent says: success", face="bold", color=color)
        c.text(278, 436, "“I followed the guidelines.”", color=mix(BACKGROUND, WHITE, done))


STEPS = (
    "Get the skills to the model",
    "Report which ones it opened",
    "Say when to open each one",
    "Let it read the skill's files only",
    "Check all of it before the first ticket",
    "What must never happen: refused in code",
)


def steps(c: Canvas, now: float) -> None:
    c.text(150, 52, "You fix it in six steps", size=44, face="bold")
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
    ("Prove that a skill was used", "instead of hoping so"),
    ("Find out why one is missing", "in a second, without paying for a model"),
    ("Decide what belongs in code", "and what can stay in a skill"),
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
    Scene(
        "An agent can have your rules next to it, never open them, and say it followed them.",
        5.5,
        title,
    ),
    Scene(
        "A skill is a guide for the agent. It sees one line of it, and the rest only when it "
        "opens it.",
        9,
        one_line,
    ),
    Scene("Each of these can go wrong, and no error tells you.", 9, chain),
    Scene(
        "So the agent works without the rules, and pays what it shouldn't. Nobody notices.",
        7.5,
        damage,
    ),
    Scene("You write each fix yourself. A free check tells you when it works.", 12, steps),
    Scene("You can use this on any agent with skills.", 9, abilities),
    Scene("No API key and no cost: the model in this lesson is played by a script.", 6, start),
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Draw the explainer for lesson 9.")
    parser.add_argument("--stills", type=Path, metavar="DIR", help="only write pictures, here")
    stills = parser.parse_args().stills
    if stills is not None:
        write_stills(SCENES, stills)
        return
    write_video(SCENES, HERE / f"{NAME}.mp4")
    SCENES[0].frame(1.0, 1, len(SCENES)).save(HERE / f"{NAME}-poster.png", optimize=True)


if __name__ == "__main__":
    main()
