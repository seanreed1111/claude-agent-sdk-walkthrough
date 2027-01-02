"""What ``lesson further`` prints."""

from __future__ import annotations

import tempfile
from functools import partial
from pathlib import Path

from tools_that_work.further.building import SERVICES, Building, building_server, tool_name
from tools_that_work.further.lab import (
    ERRANDS,
    AddTools,
    all_in_full,
    ask_for_a_week,
    book_without_an_answer,
    find_tools,
    play_visit,
)
from tools_that_work.further.step_7 import with_many_tools
from tools_that_work.further.step_8 import with_a_last_limit
from tools_that_work.load import answer, further, load_tools

# Modules from the vendor's manual, in words. For when you can't change the names.
_MODULES = [f"m{s.module:02} is for {e}" for s, e in zip(SERVICES, ERRANDS, strict=False)]
LEGEND = f"In the tools of the building, {', '.join(_MODULES)}."
VISITS: tuple[tuple[str, AddTools, bool, str], ...] = (
    ("all in full, the vendor's names", all_in_full, False, ""),
    ("searched, the vendor's names", with_many_tools, False, ""),
    ("searched, names in the prompt", with_many_tools, False, LEGEND),
    ("searched, clear names", with_many_tools, True, ""),
)
PARKING, LUNCH, LOCKER, PRINT = (SERVICES[n] for n in (0, 1, 2, 5))
PEOPLE_SAY = {
    "parking space": PARKING,
    "park the car": PARKING,
    "coffee": LUNCH,
    "bags": LOCKER,
    "somewhere to leave my bags": LOCKER,
    "poster": PRINT,
}


async def show_many_tools() -> None:
    """A visitor comes: one room, and three errands that need tools of the building."""
    print(f"{'50 tools':34}{'sent at the start':21}{'requests':10}not done")
    for name, add, has_clear_names, prompt in VISITS:
        played = await play_visit(
            load_tools(answer(6)), add, has_clear_names=has_clear_names, prompt=prompt
        )
        missing = ", ".join(played.missing) or "nothing"
        size = f"{played.sent_first:,} characters"
        print(f"{name:34}{size:21}{len(played.requests):<10}{missing}")
    print("\nWhere Claude Code's search puts the right tool")
    vendors = await find_tools(building_server(Building(), has_clear_names=False), *PEOPLE_SAY)
    clear = await find_tools(building_server(Building(), has_clear_names=True), *PEOPLE_SAY)
    print(f"  {'what was searched for':30}{"the vendor's names":22}clear names")
    for words, service in PEOPLE_SAY.items():
        first = place(vendors[words], tool_name(service, "book", has_clear_names=False))
        second = place(clear[words], tool_name(service, "book", has_clear_names=True))
        print(f"  {words:30}{first:22}{second}")


def place(found: list[str], wanted: str) -> str:
    return f"{found.index(wanted) + 1} of {len(found)}" if wanted in found else "not found"


def edited(folder: Path, name: str, old: str, new: str) -> Path:
    """A copy of step 8 with one thing changed."""
    text = further(8).read_text(encoding="utf-8")
    assert old in text
    path = folder / f"{name}.py"
    path.write_text(text.replace(old, new), encoding="utf-8")
    return path


def without_the_thread(folder: Path) -> Path:
    """Marked for reading, and the call to the booking system blocks."""
    threaded = "return await anyio.to_thread.run_sync(ask, abandon_on_cancel=True)"
    return edited(folder, "without_the_thread", threaded, "return ask()")


def in_a_hurry(folder: Path) -> Path:
    return edited(folder, "in_a_hurry", "PATIENCE = 10.0", "PATIENCE = 1.0")


one_second = partial(with_a_last_limit, milliseconds=1_000)


async def show_slow_tools() -> None:
    """Five questions at once, and a booking whose answer never comes."""
    with tempfile.TemporaryDirectory() as folder:
        print(f"{'Five questions, 0.4 seconds each':36}{'at once':9}all answered after")
        for name, path in (
            ("step 6", answer(6)),
            ("step 6, marked as read-only", without_the_thread(Path(folder))),
            ("step 8, marked and in a thread", further(8)),
        ):
            week = await ask_for_a_week(load_tools(path), 0.4)
            print(f"{name:36}{week.most_at_once:<9}{week.seconds:.1f} seconds")
        print(f"\n{'A booking without an answer':36}{'booked':9}what the model read")
        for name, path, change in (
            ("step 6", answer(6), None),
            ("step 4, MCP_TOOL_TIMEOUT", answer(4), one_second),
            ("step 6, MCP_TOOL_TIMEOUT", answer(6), one_second),
            ("step 8, its own limit", in_a_hurry(Path(folder)), None),
        ):
            ended = await book_without_an_answer(load_tools(path), change=change, stop_after=8)
            told = ended.told or "nothing. The lab stopped it after 8 seconds"
            print(f"{name:36}{ended.times_booked:<9}{told}")
