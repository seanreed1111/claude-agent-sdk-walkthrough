"""Draws a short, silent explainer video with captions, from plain Python.

A video is a list of ``Scene``s. Each scene has a caption, a length and a function that draws one
frame: it gets a ``Canvas`` and how far the scene is, from 0 to 1. Pillow draws, ffmpeg encodes.
See ``lesson_08_long_runs.py`` for a storyboard to copy.

Sizes are chosen for a phone. The picture is 1280 wide, and a phone shows it at about a third of
that, so nothing here should be written smaller than ``SMALL``. And a player lays its buttons over
the bottom of the picture, often for as long as it plays. They cover about 75 pixels of a phone's
screen, which is why nothing is written below ``BUTTONS_TOP``.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT, FPS = 1280, 960, 24
CAPTION_TOP, BUTTONS_TOP = 548, 720  # the drawing, then the caption, then room for buttons
SMALL, TEXT, CAPTION, TITLE = 34, 40, 44, 76

# Each text colour has a contrast of at least 4.5 to 1 on BACKGROUND, PANEL and BAR.
BACKGROUND, PANEL, BAR, LINE = "#0d1117", "#1c232d", "#000000", "#4b5563"
WHITE, GREY, BLUE, RED, GREEN, AMBER = (
    "#f0f6fc", "#b1bac4", "#79c0ff", "#ff9b94", "#56d364", "#f2cc60",
)  # fmt: skip

FONTS = Path("/usr/share/fonts")
FACES = {
    "regular": FONTS / "opentype/inter/Inter-Regular.otf",
    "bold": FONTS / "opentype/inter/Inter-Bold.otf",
    "code": FONTS / "truetype/dejavu/DejaVuSansMono.ttf",
}
_fonts: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def font(face: str, size: int) -> ImageFont.FreeTypeFont:
    if (face, size) not in _fonts:
        _fonts[face, size] = ImageFont.truetype(str(FACES[face]), size)
    return _fonts[face, size]


def during(now: float, start: float, end: float) -> float:
    """How far a part of the scene is: 0 before ``start``, 1 after ``end``, eased in between."""
    x = min(1.0, max(0.0, (now - start) / (end - start)))
    return x * x * (3 - 2 * x)


def mix(a: str, b: str, amount: float) -> str:
    """The colour between two colours. Fading text is text that moves towards its background."""
    pairs = ((int(a[i : i + 2], 16), int(b[i : i + 2], 16)) for i in (1, 3, 5))
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in pairs)


class Canvas:
    def __init__(self) -> None:
        self.image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
        self.draw = ImageDraw.Draw(self.image)

    def text(
        self, x: float, y: float, words: str, *, size: int = TEXT, color: str = WHITE,
        face: str = "regular", anchor: str = "lm",
    ) -> None:  # fmt: skip
        """``anchor`` as in Pillow: l, m or r, and then m for the middle of the line."""
        width = self.draw.textlength(words, font=font(face, size))
        left = {"l": x, "m": x - width / 2, "r": x - width}[anchor[0]]
        if left < 0 or left + width > WIDTH:
            raise ValueError(f"this runs off the picture: {words!r}")
        if y + size / 2 > BUTTONS_TOP:
            raise ValueError(f"a player's buttons would cover this: {words!r}")
        self.draw.text((x, y), words, font=font(face, size), fill=color, anchor=anchor)

    def box(
        self, x: float, y: float, w: float, h: float, *, fill: str = PANEL, line: str = LINE,
        thick: int = 3,
    ) -> None:  # fmt: skip
        self.draw.rounded_rectangle((x, y, x + w, y + h), 14, fill, line, thick)

    def strike(self, x1: float, x2: float, y: float, color: str) -> None:
        self.draw.line((x1, y, x2, y), color, 4)

    def tick(self, x: float, y: float, color: str = GREEN) -> None:
        self.draw.line([(x, y), (x + 11, y + 12), (x + 32, y - 14)], color, 7, joint="curve")

    def caption(self, words: str) -> None:
        self.draw.rectangle((0, CAPTION_TOP, WIDTH, BUTTONS_TOP), BAR)
        lines = self._wrap(words, WIDTH - 120)
        if len(lines) > 3:
            raise ValueError(f"a caption of {len(lines)} lines: {words!r}")
        middle = (CAPTION_TOP + BUTTONS_TOP) / 2
        for i, line in enumerate(lines):
            y = middle + (i - (len(lines) - 1) / 2) * (CAPTION + 10)
            self.text(WIDTH / 2, y, line, size=CAPTION, anchor="mm")

    def progress(self, place: int, scenes: int) -> None:
        """A dot for each scene. It may be covered: nobody misses it."""
        for i in range(1, scenes + 1):
            x, y = WIDTH / 2 + (i - (scenes + 1) / 2) * 44, (BUTTONS_TOP + HEIGHT) / 2
            self.draw.ellipse((x - 9, y - 9, x + 9, y + 9), BLUE if i == place else LINE)

    def _wrap(self, words: str, width: float) -> list[str]:
        lines = [""]
        for word in words.split():
            longer = f"{lines[-1]} {word}".strip()
            if self.draw.textlength(longer, font=font("regular", CAPTION)) > width:
                lines.append(word)
            else:
                lines[-1] = longer
        return lines


@dataclass(frozen=True)
class Scene:
    caption: str
    seconds: float
    draw: Callable[[Canvas, float], None]

    def frame(self, now: float, place: int, scenes: int) -> Image.Image:
        """One picture, ``place`` being the number of this scene out of ``scenes``."""
        canvas = Canvas()
        self.draw(canvas, now)
        canvas.caption(self.caption)
        canvas.progress(place, scenes)
        return canvas.image


def write_stills(scenes: Sequence[Scene], folder: Path) -> None:
    """One picture from the middle and one from the end of each scene, to look at first."""
    folder.mkdir(parents=True, exist_ok=True)
    for i, scene in enumerate(scenes, 1):
        for name, now in (("middle", 0.5), ("end", 1.0)):
            scene.frame(now, i, len(scenes)).save(folder / f"scene-{i}-{name}.png")


def write_video(scenes: Sequence[Scene], target: Path) -> None:
    command = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24"]
    command += ["-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS), "-i", "-", "-an"]
    command += ["-c:v", "libx264", "-crf", "20", "-preset", "slow", "-pix_fmt", "yuv420p"]
    command += ["-movflags", "+faststart", str(target)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as ffmpeg:
        assert ffmpeg.stdin is not None
        for place, scene in enumerate(scenes, 1):
            count = round(scene.seconds * FPS)
            for i in range(count):
                ffmpeg.stdin.write(scene.frame(i / (count - 1), place, len(scenes)).tobytes())
    if ffmpeg.returncode:
        raise RuntimeError(f"ffmpeg failed with {ffmpeg.returncode}")
