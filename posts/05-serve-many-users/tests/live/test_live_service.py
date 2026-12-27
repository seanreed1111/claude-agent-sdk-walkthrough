"""Three messages to the real model. Each stops at $0.25, so the most is about $0.75."""

from __future__ import annotations

from pathlib import Path

import pytest

from dep_doctor.config import Settings
from dep_doctor.server import build
from tests.fakes import TOKENS
from tests.integration.conftest import EXAMPLES, User, serve

pytestmark = [pytest.mark.live, pytest.mark.anyio]


async def test_two_users_and_a_follow_up(live_settings: Settings, tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        ANTHROPIC_API_KEY=live_settings.anthropic_api_key,
        model=live_settings.model,
        max_budget_usd=0.25,
        workspaces_dir=EXAMPLES,
        database_path=tmp_path / "live.db",
        demo_tokens=TOKENS,
    )
    async with serve(build(settings)) as url:
        alice, bob = User(url, "alice"), User(url, "bob")
        async with alice.http, bob.http:
            alice.http.timeout = bob.http.timeout = 150
            shop, blog = await alice.start("shop"), await bob.start("blog")
            first = await alice.answer(shop, "Which pinned package is riskiest? One sentence.")
            print(first)
            async with bob.watch(blog, "Which packages does this project pin?") as events:
                seen = [event async for event in events]
            print(seen[-1])
            assert seen[-1]["kind"] == "answered"
            assert "flask" in seen[-1]["text"].lower()
            assert "jinja2" not in seen[-1]["text"].lower()
            second = await alice.answer(shop, "Which package did you just name? One word.")
            print(second)
            assert second.strip(" .`*\n").split()[0].lower() in first.lower()
