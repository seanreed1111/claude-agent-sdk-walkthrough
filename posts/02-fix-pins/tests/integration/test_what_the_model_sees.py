"""The real bundled CLI, a scripted model, and a look at what the request contained."""

from __future__ import annotations

import dataclasses
import io
import json
from pathlib import Path
from typing import Any

import pytest

from dep_doctor.agent import audit_once
from dep_doctor.keys import StaticKeyProvider
from dep_doctor.options import build_options
from dep_doctor.prompts import AUDIT_PROMPT
from dep_doctor.runner import SdkRunner
from tests.fakes import FAKE_KEY, FakeIndex, make_settings
from tests.scripted_api import Block, ScriptedApi, call, say

pytestmark = pytest.mark.anyio


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """The project being audited, with a .env the permission gate keeps the agent out of."""
    folder = tmp_path.resolve() / "project"
    folder.mkdir()
    (folder / ".env").write_text("ANTHROPIC_API_KEY=sk-ant-api03-FAKEFAKEFAKE-from-dotenv\n")
    return folder


async def request_text(
    prompt: str,
    folder: Path,
    config_dir: Path,
    first_call: Block | None = None,
    **overrides: Any,
) -> str:
    """Run one audit with our real options; return everything the model was sent."""
    options = build_options(make_settings(), folder, StaticKeyProvider(FAKE_KEY), FakeIndex())
    # The scripted model answers in plain text, so leave the report format out.
    options = dataclasses.replace(options, output_format=None, **overrides)
    turns = [[say("done")]] if first_call is None else [[first_call], [say("done")]]
    with ScriptedApi(turns) as api:
        env = {
            **options.env,
            "ANTHROPIC_BASE_URL": api.url,
            "CLAUDE_CONFIG_DIR": str(config_dir),
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        }
        options = dataclasses.replace(options, env=env)
        await audit_once(SdkRunner(), options, prompt, io.StringIO())
    return json.dumps(api.requests)


QUESTION = "What does @.env say?"


async def test_a_mention_cannot_get_past_the_permission_gate(folder: Path, tmp_path: Path) -> None:
    sent = await request_text(QUESTION, folder, tmp_path / "config")
    assert QUESTION in sent
    assert "from-dotenv" not in sent


async def test_without_verbatim_prompts_the_file_is_sent(folder: Path, tmp_path: Path) -> None:
    """Why the option is there. If this fails, the SDK's default has changed."""
    sent = await request_text(QUESTION, folder, tmp_path / "config", verbatim_prompts=False)
    assert "from-dotenv" in sent


async def test_the_users_own_claude_config_stays_out(folder: Path, tmp_path: Path) -> None:
    config = tmp_path / "config"
    slug = "".join(c if c.isalnum() else "-" for c in str(folder))
    memory = config / "projects" / slug / "memory" / "MEMORY.md"
    memory.parent.mkdir(parents=True)
    memory.write_text("note-from-auto-memory")
    (config / "CLAUDE.md").write_text("note-from-user-claude-md")

    sent = await request_text(AUDIT_PROMPT, folder, config)
    assert "note-from" not in sent

    # setting_sources=[] alone keeps CLAUDE.md out, but not auto memory.
    memory_on = {
        "ANTHROPIC_API_KEY": FAKE_KEY.get_secret_value(),
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "0",
    }
    sent = await request_text(AUDIT_PROMPT, folder, config, env=memory_on)
    assert "note-from-user-claude-md" not in sent
    assert "note-from-auto-memory" in sent


@pytest.mark.parametrize("path", ["~", " ~", " {outside}", "\ufeff{outside}"])
async def test_glob_cannot_list_a_folder_outside_the_project(
    folder: Path, tmp_path: Path, path: str
) -> None:
    """The CLI trims the path and expands "~" after the hook has seen the raw text."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "private-file-name.txt").write_text("")
    glob = call("Glob", pattern="*.txt", path=path.format(outside=outside))
    env = {"ANTHROPIC_API_KEY": FAKE_KEY.get_secret_value(), "HOME": str(outside)}

    sent = await request_text(AUDIT_PROMPT, folder, tmp_path / "config", glob, env=env)
    assert "private-file-name" not in sent
    assert "is outside the project" in sent


@pytest.mark.parametrize(
    ("name", "tool_input"),
    [
        ("Read", {"file_path": "{folder}/notes.txt"}),
        ("Read", {"file_path": "{folder}/way-out/private-file-name.txt"}),
        ("Glob", {"pattern": "*.txt", "path": "{folder}/way-out"}),
        ("Glob", {"pattern": "way-out/*"}),
        ("Glob", {"pattern": "**/*.txt"}),
    ],
)
async def test_links_in_the_project_are_no_way_around_the_gate(
    folder: Path, tmp_path: Path, name: str, tool_input: dict[str, str]
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "private-file-name.txt").write_text("text-from-outside")
    (folder / "way-out").symlink_to(outside)
    (folder / "notes.txt").symlink_to(folder / ".env")

    first_call = call(name, **{key: v.format(folder=folder) for key, v in tool_input.items()})
    sent = await request_text(AUDIT_PROMPT, folder, tmp_path / "config", first_call)
    assert "tool_result" in sent
    assert "from-dotenv" not in sent
    assert "text-from-outside" not in sent
    if name == "Glob":  # for Read, the name is in the call itself
        assert "private-file-name" not in sent
