"""The real bundled CLI, a scripted model, and a look at what the request contained."""

from __future__ import annotations

import dataclasses
import io
import json
from pathlib import Path

import pytest
from claude_agent_sdk import ClaudeAgentOptions

from dep_doctor.agent import audit_once
from dep_doctor.keys import StaticKeyProvider
from dep_doctor.options import build_options
from dep_doctor.prompts import audit_prompt
from dep_doctor.runner import SdkRunner
from tests.fakes import FAKE_KEY, make_settings
from tests.scripted_api import ScriptedApi, say

pytestmark = pytest.mark.anyio

PYPROJECT = """\
[project]
name = "orders"
# see {mention}
dependencies = ["requests==2.31.0"]
"""


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder dep-doctor is started from, with its own .env, as in the README's setup."""
    folder = tmp_path / "walkthrough"
    folder.mkdir()
    (folder / ".env").write_text("ANTHROPIC_API_KEY=sk-ant-api03-FAKEFAKEFAKE-from-dotenv\n")
    monkeypatch.chdir(folder)
    return folder


async def request_text(prompt: str, config_dir: Path, **overrides: object) -> str:
    """Run one audit with our real options; return everything the model was sent."""
    options: ClaudeAgentOptions = build_options(make_settings(), StaticKeyProvider(FAKE_KEY))
    with ScriptedApi([[say("done")]]) as api:
        env = {
            **options.env,
            "ANTHROPIC_BASE_URL": api.url,
            "CLAUDE_CONFIG_DIR": str(config_dir),
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        }
        options = dataclasses.replace(options, env=env, **overrides)  # type: ignore[arg-type]
        await audit_once(SdkRunner(), options, prompt, io.StringIO())
    return json.dumps(api.requests)


async def test_a_mention_in_the_pasted_file_stays_plain_text(folder: Path, tmp_path: Path) -> None:
    sent = await request_text(audit_prompt(PYPROJECT.format(mention="@.env")), tmp_path / "config")
    assert "see @.env" in sent
    assert "from-dotenv" not in sent


async def test_a_path_outside_the_folder_stays_plain_text(folder: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_text("contents-of-outside")
    prompt = audit_prompt(PYPROJECT.format(mention=f"@{outside}"))
    sent = await request_text(prompt, tmp_path / "config")
    assert "contents-of-outside" not in sent


async def test_without_verbatim_prompts_the_file_is_sent(folder: Path, tmp_path: Path) -> None:
    """Why the option is there. If this fails, the SDK's default has changed."""
    prompt = audit_prompt(PYPROJECT.format(mention="@.env"))
    sent = await request_text(prompt, tmp_path / "config", verbatim_prompts=False)
    assert "from-dotenv" in sent
