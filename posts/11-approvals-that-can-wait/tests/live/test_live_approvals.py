"""Plays one invoice over two days with the real Claude model. It costs money.

So it's off by default. It runs only with APPROVALS_THAT_WAIT_TESTS_USE_LIVE_API=true, in the
environment or in .env. Each run ends once it has spent more than
APPROVALS_THAT_WAIT_MAX_BUDGET_USD.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
from claude_agent_sdk import query

from approvals_that_wait.agent import Office, shared_options
from approvals_that_wait.book import SqliteBook
from approvals_that_wait.config import Settings
from approvals_that_wait.jobs import EASY, LAPTOP, MONDAY, problem, text
from approvals_that_wait.load import LAST_STEP, answer, load_approvals

pytestmark = [pytest.mark.live, pytest.mark.anyio]


@pytest.fixture(scope="session")
def live_settings() -> Settings:
    settings = Settings()
    if not settings.tests_use_live_api:
        pytest.skip("live tests are off (set APPROVALS_THAT_WAIT_TESTS_USE_LIVE_API=true)")
    return settings


async def test_a_laptop_is_paid_after_the_yes(live_settings: Settings, tmp_path: Path) -> None:
    bank, book = EASY.bank(), SqliteBook(tmp_path / "book.sqlite")
    options = replace(shared_options(live_settings), cwd=tmp_path)
    office = Office(bank, book, MONDAY, options, query)
    await load_approvals(answer(LAST_STEP)).start(office, text([LAPTOP]))
    (question,) = book.unanswered()
    print(question.question)
    assert not bank.payments
    book.answer(question.call_id, yes=True, reason="", on=MONDAY)
    later = replace(office, today=MONDAY + timedelta(1))
    await load_approvals(answer(LAST_STEP)).resume(later)
    assert problem(LAPTOP, bank, book.all()) == ""
