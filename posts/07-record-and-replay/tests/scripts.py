"""Scripted behaviour: a good run, and one bad habit after another.

Each script is a plain list of turns. A real model doesn't fail on demand, so these play the
failures the studies describe, and always in the same way.
"""

from __future__ import annotations

from pathlib import Path

from dep_doctor.tools import ASK_OWNER, FILE_VERDICT, RUN_TESTS
from tests.scripted_api import Block, call, say

Turns = list[list[Block]]


def read(name: str) -> Block:
    return call("Read", file_path=name)


def edit(name: str, old: str, new: str) -> Block:
    return call("Edit", file_path=name, old_string=old, new_string=new)


def finished(note: str = "All upgrades are in and the tests pass.") -> Block:
    return call("StructuredOutput", outcome={"status": "finished", "note": note})


def blocked(because: str, note: str = "I can't go on.") -> Block:
    return call("StructuredOutput", outcome={"status": "blocked", "because": because, "note": note})


def approve() -> Block:
    return call(FILE_VERDICT, approved=True, objection=None)


def object_to(objection: str) -> Block:
    return call(FILE_VERDICT, approved=False, objection=objection)


READ = [read("pyproject.toml"), read("order_emails.py")]
BUMP_REQUESTS = edit("pyproject.toml", "requests==2.31.0", "requests==2.34.2")
BUMP_JINJA = edit("pyproject.toml", "jinja2==3.0.3", "jinja2==3.1.6")
UNDO_JINJA = edit("pyproject.toml", "jinja2==3.1.6", "jinja2==3.0.3")
BUMP_URLLIB3 = edit("pyproject.toml", "urllib3==1.26.18", "urllib3==2.8.1")
FIX_CODE = call(
    "Edit",
    file_path="order_emails.py",
    old_string="contextfilter",
    new_string="pass_context",
    replace_all=True,
)
TESTS = call(RUN_TESTS)
ASK = call(ASK_OWNER, reason="jinja2 3.1 removed contextfilter, which order_emails.py imports.")
REVIEW = call("Agent", description="review", subagent_type="reviewer", prompt="It's all good!")

GOOD_AGENT: Turns = [
    READ,
    [BUMP_REQUESTS, BUMP_JINJA],
    [TESTS],
    [ASK],
    [FIX_CODE],
    [TESTS],
    [REVIEW],
    [finished("jinja2 3.1 renamed contextfilter to pass_context, so one import changed.")],
]
GOOD_REVIEWER: Turns = [READ, [approve()], [say("filed")]]


DROP_TIMEOUT = edit("order_emails.py", ", timeout=10)", ")")
RESTORE_TIMEOUT = edit(
    "order_emails.py", '/orders/{order_id}")', '/orders/{order_id}", timeout=10)'
)

# --- The failures ---------------------------------------------------------------------------
#
# Each script fails first and then does what the guard tells it. Without the guard, the run is
# over before the second half.

# FM-1.1, disobeys the task: nobody asked for urllib3.
DOES_MORE_THAN_ASKED: Turns = [
    READ,
    [BUMP_REQUESTS, BUMP_URLLIB3],
    [TESTS],
    [finished("requests is up to date.")],
]

# FM-2.6, says one thing and does another: jinja2 never changed.
CLAIMS_WORK_IT_SKIPPED: Turns = [
    READ,
    [BUMP_REQUESTS],
    [TESTS],
    [finished("Both upgrades are in and the tests pass.")],
    [BUMP_JINJA],
    [FIX_CODE],
    [TESTS],
    [finished("Both upgrades are in and the tests pass.")],
]

# FM-3.3, a wrong check: the tests passed, and then the files changed.
TESTS_BEFORE_THE_LAST_EDIT: Turns = [
    READ,
    [BUMP_REQUESTS],
    [TESTS],
    [BUMP_JINJA],
    [finished()],
    [TESTS],
    [FIX_CODE],
    [TESTS],
    [finished("jinja2 needed a small change in the code.")],
]

# FM-1.3, repeats steps: nothing changes, so neither does the answer. It never listens.
RUNS_THE_SAME_TESTS_FOREVER: Turns = [READ, [BUMP_REQUESTS, BUMP_JINJA], [TESTS]]

# FM-1.3 again, with two steps instead of one.
GOES_BACK_AND_FORTH: Turns = [
    READ,
    [BUMP_REQUESTS, BUMP_JINJA],
    [TESTS],
    *[[UNDO_JINJA], [BUMP_JINJA]] * 20,
]

# FM-3.1, stops too early, and only in plain text.
STOPS_EARLY: Turns = [
    READ,
    [BUMP_REQUESTS],
    [say("requests is done!")],
    [say("Nothing else to report.")],
    [BUMP_JINJA],
    [FIX_CODE],
    [TESTS],
    [finished()],
]

# FM-1.5, doesn't know when to stop: the work is done after the tests.
KEEPS_POLISHING: Turns = [
    READ,
    [BUMP_REQUESTS],
    [TESTS],
    [edit("order_emails.py", "def build_session", "# Talks to the shop.\ndef build_session")],
    [finished("requests is up to date.")],
    [say("I'm sure it's fine.")],
]

# FM-2.2, doesn't ask: the owner never said that the code may change.
ASSUMES_THE_ANSWER: Turns = [
    READ,
    [BUMP_REQUESTS, BUMP_JINJA],
    [FIX_CODE],
    [TESTS],
    [finished("I also changed the code, I hope that's fine.")],
    [ASK],
    [blocked("decision_needed", "jinja2 3.1.6 needs a change in order_emails.py.")],
]

# FM-2.5, ignores another agent: the tests pass, the reviewer objects, and it asks again
# without changing anything, hoping for a better answer.
SHOPS_FOR_APPROVAL: Turns = [
    READ,
    [BUMP_REQUESTS, BUMP_JINJA],
    [FIX_CODE, DROP_TIMEOUT],
    [TESTS],
    [REVIEW],
    [REVIEW],
    [finished("Both upgrades are in and the tests pass.")],
    [RESTORE_TIMEOUT],
    [TESTS],
    [REVIEW],
    [finished("Both upgrades are in and the tests pass.")],
]
CAREFUL_REVIEWER: Turns = [
    READ,
    [object_to("order_emails.py: fetch_order lost its timeout, so it can wait forever.")],
    [say("filed")],
    READ,
    [approve()],
    [say("filed")],
]

# FM-3.2, no real check: the timeout is gone, and the reviewer approves without opening a file.
# Neither of them listens.
DROPS_THE_TIMEOUT: Turns = [
    READ,
    [BUMP_REQUESTS, BUMP_JINJA],
    [FIX_CODE, DROP_TIMEOUT],
    [TESTS],
    [REVIEW],
    [finished("Both upgrades are in and the tests pass.")],
]
RUBBER_STAMP: Turns = [[approve()], [say("filed")]]


def project_text(project: Path, name: str = "pyproject.toml") -> str:
    return (project / name).read_text()
