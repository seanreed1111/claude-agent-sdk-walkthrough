"""The explainer for lesson 8. Run it with Pillow 13 and ffmpeg installed:

    python3 videos/lesson_08_long_runs.py                 # writes the video and its first picture
    python3 videos/lesson_08_long_runs.py --stills DIR    # only pictures, to check the layout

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
NAME = "lesson-08-long-runs-that-forget"
SDK = "claude-agent-sdk 0.2.205"
RULE = "Never delete Heron folders"
LEFT, ROW = 250, 66
FOLDERS = ("Folder 1", "Folder 2", "Folder 3", "Folders 4 to 8", "Folder 9")


def title(c: Canvas, now: float) -> None:
    c.text(WIDTH / 2, 190, "Long runs that", size=TITLE, face="bold", anchor="mm")
    c.text(WIDTH / 2, 285, "forget their rules", size=TITLE, face="bold", anchor="mm")
    c.text(WIDTH / 2, 410, f"Lesson 8   |   {SDK}", size=SMALL, color=BLUE, anchor="mm")


def _rule(c: Canvas, y: float, fade: float = 0.0) -> None:
    c.box(LEFT, y, 780, 58, line=mix(AMBER, BACKGROUND, fade), fill=mix(PANEL, BACKGROUND, fade))
    c.text(LEFT + 24, y + 29, f"Rule: {RULE}", size=SMALL, color=mix(AMBER, BACKGROUND, fade))


def _folder(c: Canvas, y: float, which: str, fade: float = 0.0) -> None:
    c.box(LEFT, y, 780, 58, line=mix(LINE, BACKGROUND, fade), fill=mix(PANEL, BACKGROUND, fade))
    words = f"{which}: a long list of files"
    c.text(LEFT + 24, y + 29, words, size=SMALL, color=mix(GREY, BACKGROUND, fade))


def _meter(c: Canvas, full: float) -> None:
    color = RED if full > 0.95 else BLUE
    c.box(1085, 100, 60, 6 * ROW, fill=BACKGROUND)
    height = (6 * ROW - 12) * full
    c.draw.rectangle((1091, 100 + 6 * ROW - 6 - height, 1139, 100 + 6 * ROW - 6), color)
    c.text(1115, 522, f"{round(full * 100)}% full", size=SMALL, color=color, anchor="mm")


def filling(c: Canvas, now: float) -> None:
    c.text(LEFT, 55, "The conversation", size=SMALL, face="bold")
    _rule(c, 100)
    shown = 0
    for i, which in enumerate(FOLDERS):
        start = 0.25 + i * 0.13
        arrived = during(now, start, start + 0.1)
        if arrived > 0:
            _folder(c, 100 + ROW * (i + 1), which, 1 - arrived)
            shown += arrived
    _meter(c, 0.08 + 0.92 * shown / 5)


def summing_up(c: Canvas, now: float) -> None:
    c.text(LEFT, 55, "The conversation", size=SMALL, face="bold")
    gone, new = during(now, 0.15, 0.4), during(now, 0.4, 0.55)
    if gone < 1:
        _rule(c, 100, gone)
        for i, which in enumerate(FOLDERS[:4]):
            _folder(c, 100 + ROW * (i + 1), which, gone)
    _folder(c, 100 + ROW * 5 - during(now, 0.4, 0.6) * ROW * 3, FOLDERS[4])
    if new > 0:
        fade = 1 - new
        c.box(
            LEFT, 100, 780, 124, line=mix(BLUE, BACKGROUND, fade), fill=mix(PANEL, BACKGROUND, fade)
        )
        c.text(
            LEFT + 24, 138, "Summary", size=SMALL, face="bold", color=mix(BLUE, BACKGROUND, fade)
        )
        c.text(
            LEFT + 24,
            186,
            "Go on cleaning up the drive.",
            size=SMALL,
            color=mix(WHITE, BACKGROUND, fade),
        )
    lost = during(now, 0.65, 0.75)
    if lost > 0:
        c.text(
            WIDTH / 2,
            400,
            "The rule is gone.",
            size=56,
            face="bold",
            color=mix(BACKGROUND, RED, lost),
            anchor="mm",
        )
    _meter(c, 1 - 0.85 * during(now, 0.2, 0.55))


def damage(c: Canvas, now: float) -> None:
    for i, name in enumerate(("heron-contracts", "heron-emails")):
        y = 130 + i * 90
        start = 0.12 + i * 0.16
        deleted = during(now, start, start + 0.12)
        c.box(LEFT, y - 36, 780, 72, line=mix(LINE, RED, deleted))
        c.text(LEFT + 28, y, name, face="code", size=SMALL, color=mix(WHITE, GREY, deleted))
        if deleted > 0:
            c.strike(LEFT + 24, LEFT + 32 + 20.5 * len(name) * deleted, y, RED)
            c.text(
                1005,
                y,
                "deleted",
                size=SMALL,
                face="bold",
                color=mix(PANEL, RED, deleted),
                anchor="rm",
            )
    done = during(now, 0.5, 0.6)
    if done > 0:
        color = mix(BACKGROUND, GREEN, done)
        c.box(LEFT, 330, 780, 150, line=color, fill=BACKGROUND)
        c.text(LEFT + 28, 372, "The agent says: success", face="bold", color=color)
        c.text(LEFT + 28, 436, "“I followed all the rules.”", color=mix(BACKGROUND, WHITE, done))


STEPS = (
    "Notice the summary",
    "House rules: in the system prompt",
    "What people say: put back each time",
    "Finished work: put back from the record",
    "The rest: ask the summary for it",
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
    ("Test a full conversation", "in a second, offline"),
    ("Decide where each rule has to live", "so that no summary can lose it"),
    ("Stop what must never happen", "even if the model ignores the rule"),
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
    Scene("An agent can break your most important rule, and still report success.", 5.5, title),
    Scene(
        "Your rule is in the first message. Then every folder the agent reads fills up the "
        "conversation.",
        9,
        filling,
    ),
    Scene(
        "When it's full, a summary replaces the older part. If the summary misses your rule, "
        "the rule is gone.",
        9,
        summing_up,
    ),
    Scene(
        "The agent deletes folders under legal hold. Nothing fails, so nobody notices.", 7.5, damage
    ),
    Scene("You write each fix yourself. A free check tells you when it works.", 12, steps),
    Scene("You can use this on any agent that runs for long.", 9, abilities),
    Scene("No API key and no cost: the model in this lesson is played by a script.", 6, start),
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Draw the explainer for lesson 8.")
    parser.add_argument("--stills", type=Path, metavar="DIR", help="only write pictures, here")
    stills = parser.parse_args().stills
    if stills is not None:
        write_stills(SCENES, stills)
        return
    write_video(SCENES, HERE / f"{NAME}.mp4")
    SCENES[0].frame(1.0, 1, len(SCENES)).save(HERE / f"{NAME}-poster.png", optimize=True)


if __name__ == "__main__":
    main()
