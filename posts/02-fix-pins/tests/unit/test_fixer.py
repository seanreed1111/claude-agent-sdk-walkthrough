"""The endings that are hard to stage with the real CLI: it dies, or the rewind fails."""

from __future__ import annotations

import io
import shutil
import signal
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import anyio
import pytest
from claude_agent_sdk import ClaudeAgentOptions, CLIConnectionError, Message, UserMessage

from dep_doctor.checks import CheckLog
from dep_doctor.fixer import FixResult, fix
from dep_doctor.gate import Gate
from dep_doctor.plan import Upgrade, UpgradePlan
from tests.fakes import FakeChecks, result_message

PROJECT = Path(__file__).parents[2] / "examples" / "order-emails"
PLAN = UpgradePlan(
    upgrades=[
        Upgrade(name="jinja2", pinned="3.0.3", ceiling="3.1.6", severity="low", advisories=[])
    ],
    skipped=[],
)
pytestmark = pytest.mark.anyio

# A separate program whose agent edits the file and then hangs, for tests that kill it.
HANGING_RUN = """
import signal, sys
from pathlib import Path
import anyio
from dep_doctor.cli import _treat_like_ctrl_c
from tests.fakes import FakeChecks
from tests.unit.test_fixer import FakeFixClient, run

class HangingClient(FakeFixClient):
    async def receive_response(self):
        self.file.write_text("half finished")
        print("edited", flush=True)
        await anyio.sleep_forever()
        yield

async def main():
    _treat_like_ctrl_c(signal.SIGTERM, signal.SIGHUP)
    project = Path(sys.argv[1])
    await run(project, HangingClient(project / "pyproject.toml"), FakeChecks())

anyio.run(main)
"""


class FakeFixClient:
    """Edits the file like an agent would, then ends the way a test asks for."""

    def __init__(self, file: Path, ending: Exception | None = None, new: str = "3.1.6") -> None:
        self.file, self.ending, self.new = file, ending, new
        self.rewound_to: list[str] = []

    async def query(self, prompt: str) -> None:
        self.prompt = prompt

    async def receive_response(self) -> AsyncIterator[Message]:
        yield UserMessage(content=self.prompt, uuid="checkpoint-1")
        self.file.write_text(self.file.read_text().replace("3.0.3", self.new))
        yield UserMessage(content="Stop hook feedback", uuid="not-a-checkpoint")
        if self.ending is not None:
            raise self.ending
        yield result_message()

    async def rewind_files(self, user_message_id: str) -> None:
        self.rewound_to.append(user_message_id)
        raise RuntimeError("no backup")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    shutil.copytree(PROJECT, tmp_path / "p")
    return tmp_path / "p"


async def run(project: Path, client: FakeFixClient, checks: FakeChecks) -> tuple[FixResult, str]:
    @asynccontextmanager
    async def connect(options: ClaudeAgentOptions) -> AsyncIterator[FakeFixClient]:
        yield client

    out = io.StringIO()
    gate = Gate(project, checks, CheckLog())
    result = await fix(connect, ClaudeAgentOptions(), project, PLAN, gate, out)
    return result, out.getvalue()


def only_original(text: str) -> bool:
    return "jinja2==3.0.3" in text


async def test_a_failed_rewind_falls_back_to_the_copy_in_memory(project: Path) -> None:
    file = project / "pyproject.toml"
    original = file.read_bytes()
    client = FakeFixClient(file)
    result, output = await run(project, client, FakeChecks(passes=only_original))
    assert client.rewound_to == ["checkpoint-1"]
    assert "rewind failed: no backup" in output and "from the copy in memory" in output
    assert not result.is_ok and file.read_bytes() == original


async def test_a_lost_connection_is_rolled_back(project: Path) -> None:
    file = project / "pyproject.toml"
    original = file.read_bytes()
    result, _ = await run(project, FakeFixClient(file, CLIConnectionError("gone")), FakeChecks())
    assert not result.is_ok and "connection to Claude Code failed" in result.headline
    assert file.read_bytes() == original


async def test_an_interrupted_run_leaves_no_edit_behind(project: Path) -> None:
    file = project / "pyproject.toml"
    original = file.read_bytes()

    class HangingClient(FakeFixClient):
        async def receive_response(self) -> AsyncIterator[Message]:
            self.file.write_text("half finished")
            await anyio.sleep_forever()
            yield result_message()

    with anyio.move_on_after(0.1) as scope:
        await run(project, HangingClient(file), FakeChecks())
    assert scope.cancelled_caught and file.read_bytes() == original


async def test_a_run_without_a_result_is_rolled_back(project: Path) -> None:
    file = project / "pyproject.toml"
    original = file.read_bytes()

    class SilentClient(FakeFixClient):
        async def receive_response(self) -> AsyncIterator[Message]:
            self.file.write_text(self.file.read_text().replace("3.0.3", self.new))
            yield UserMessage(content=self.prompt, uuid="checkpoint-1")

    result, _ = await run(project, SilentClient(file), FakeChecks())
    assert "without a result" in result.headline and file.read_bytes() == original


async def test_an_edit_made_by_someone_else_during_the_check_is_not_kept(project: Path) -> None:
    file = project / "pyproject.toml"
    original = file.read_bytes()

    def meddle(text: str) -> bool:
        if "3.1.6" in text:
            file.write_text(text + "# saved by someone else\n")
        return True

    result, _ = await run(project, FakeFixClient(file), FakeChecks(passes=meddle))
    assert not result.is_ok and file.read_bytes() == original


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGHUP, signal.SIGINT])
async def test_a_killed_run_restores_the_file(project: Path, number: signal.Signals) -> None:
    file = project / "pyproject.toml"
    original = file.read_bytes()
    async with await anyio.open_process([sys.executable, "-c", HANGING_RUN, str(project)]) as run:
        with anyio.fail_after(20):
            assert run.stdout is not None
            await run.stdout.receive()  # the program prints a line once it has edited the file
            assert file.read_bytes() != original
            run.send_signal(number)
            assert await run.wait() != 0
    assert file.read_bytes() == original


async def test_a_change_outside_the_plan_is_rolled_back_even_if_tests_pass(project: Path) -> None:
    file = project / "pyproject.toml"
    original = file.read_bytes()
    result, _ = await run(project, FakeFixClient(file, new="9.9.9"), FakeChecks())
    assert "9.9.9 is not allowed" in result.headline and file.read_bytes() == original


async def test_failing_tests_before_the_run_start_no_agent(project: Path) -> None:
    client = FakeFixClient(project / "pyproject.toml")
    result, _ = await run(project, client, FakeChecks(passes=lambda text: False))
    assert "must pass before an upgrade" in result.headline and not hasattr(client, "prompt")
