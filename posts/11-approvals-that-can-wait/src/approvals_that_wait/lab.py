"""A safe place to play some days: temp folders, a fake key, a played model, and the real CLI."""

from __future__ import annotations

import dataclasses
import itertools
import shlex
import tempfile
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import date
from functools import partial
from pathlib import Path
from types import TracebackType
from typing import Self

import anyio
import claude_agent_sdk
from claude_agent_sdk import ClaudeAgentOptions, Message, ResultMessage

from approvals_that_wait.agent import Approvals, Office, Prompt, Query, shared_options
from approvals_that_wait.bank import InMemoryBank
from approvals_that_wait.book import Request as Question
from approvals_that_wait.book import SqliteBook
from approvals_that_wait.config import Settings
from approvals_that_wait.jobs import Job, Paper, owners_answer, paper_in, problem, text
from approvals_that_wait.played_model import PlayedModel
from approvals_that_wait.scripted_api import Request, ScriptedApi, ScriptedModel

FAKE_KEY = "sk-ant-api03-FAKEFAKEFAKE"
MAX_TURNS = 30  # a run that has lost its place would go on for ever
QUIET = 3.0  # seconds without any event. Then the program is only waiting, and the night can come
LONGEST_DAY = 90.0  # seconds, for a program that never stops

BUNDLED_CLI = Path(claude_agent_sdk.__file__).parent / "_bundled" / "claude"
SET_BY_THE_SDK = (
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_AGENT_SDK_VERSION",
    "CLAUDE_CODE_SDK_READS_SESSION_STATE",
)

Load = Callable[[], Approvals]


class Lab(AbstractContextManager["Lab"]):
    """One Claude Code home, one working folder and one scripted model. They last for all days."""

    def __init__(self, model: ScriptedModel) -> None:
        self._temp = tempfile.TemporaryDirectory(prefix="approvals-", ignore_cleanup_errors=True)
        self.root = Path(self._temp.name).resolve()
        self.cwd = self.root / "work"
        self.home = self.root / "home"
        self.cwd.mkdir()
        self.home.mkdir()
        self.api = ScriptedApi(model)
        self.results: dict[str, ResultMessage] = {}  # the last one of each session
        self.loses_hooks = False  # as if somebody had forgotten them on the way back
        self._script = itertools.count()

    def seal(self, options: ClaudeAgentOptions) -> ClaudeAgentOptions:
        """The same options, cut off from your key, your settings and the real API.

        ``ClaudeAgentOptions.env`` only adds to what your shell has exported, so the CLI is started
        by a small script that begins with an empty environment.
        """
        env = {
            **options.env,
            "ANTHROPIC_BASE_URL": self.api.url,
            "ANTHROPIC_API_KEY": FAKE_KEY,
            "HOME": str(self.home),
            "CLAUDE_CONFIG_DIR": str(self.home / ".claude"),
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "CLAUDE_CODE_MAX_RETRIES": "0",
        }
        kept = [f'{name}="${name}"' for name in ("PATH", *SET_BY_THE_SDK)]
        given = [f"{name}={shlex.quote(value)}" for name, value in env.items()]
        command = " ".join(["exec env -i", *kept, *given, shlex.quote(str(BUNDLED_CLI)), '"$@"'])
        script = self.home / f"sealed-claude-{next(self._script)}"
        script.write_text(f"#!/bin/sh\n{command}\n", encoding="utf-8")
        script.chmod(0o700)
        if self.loses_hooks and options.resume:
            options = dataclasses.replace(options, hooks=None)
        # With its own CLI, the SDK makes sure that your hooks are known before a waiting call is
        # picked up again. It can't know that this script is its own CLI, so the lab says it.
        waits = {"await-initialize": None} if options.resume else {}
        return dataclasses.replace(
            options,
            env={},
            cli_path=script,
            cwd=self.cwd,
            extra_args={**options.extra_args, **waits},
            max_turns=MAX_TURNS,
            max_budget_usd=None,  # the CLI puts a price on made-up tokens. Nothing is paid
        )

    async def query(self, *, prompt: Prompt, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        """``claude_agent_sdk.query``, with the played model behind it."""
        async for message in claude_agent_sdk.query(prompt=prompt, options=self.seal(options)):
            if isinstance(message, ResultMessage):
                self.results[message.session_id] = message
            yield message

    def __enter__(self) -> Self:
        self.api.__enter__()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.api.__exit__(exc_type, exc, traceback)
        self._temp.cleanup()


@dataclass(frozen=True)
class Event:
    """Something that the lab did or saw, for the report."""

    day: date
    what: str


@dataclass(frozen=True)
class Played:
    """Some days from start to end: what the owner was asked, and what the bank did."""

    job: Job
    bank: InMemoryBank
    questions: Sequence[Question]
    events: Sequence[Event]
    said: Sequence[str]  # the last words of each session
    requests: Sequence[Request]
    errors: Sequence[Exception]  # what your code raised

    @property
    def problems(self) -> dict[str, str]:
        """What is wrong with the money, by the name of the paper."""
        found = {p.name: problem(p, self.bank, self.questions) for p in self.job.papers}
        return {name: what for name, what in found.items() if what}


class _Days:
    """Plays the days of one job, one after the other."""

    def __init__(self, load: Load, job: Job, lab: Lab, settings: Settings) -> None:
        self._load = load
        self._job = job
        self._query: Query = lab.query
        self._home = lab.home
        self._shown = 0  # payments that are in the events already
        self._options = shared_options(settings)
        self.bank = job.bank()
        self.book = SqliteBook(lab.root / "approvals.sqlite")
        self.events: list[Event] = []
        self.errors: list[Exception] = []

    def _office(self, day: int) -> Office:
        return Office(self.bank, self.book, self._job.days[day], self._options, self._query)

    def _note(self, day: int, what: str) -> None:
        self.events.append(Event(self._job.days[day], what))

    async def play(self, count: Callable[[], int]) -> None:
        for day in range(len(self._job.days)):
            await self._daytime(day, count)
            await self._evening(day)

    async def _daytime(self, day: int, count: Callable[[], int]) -> None:
        """Your program runs until it's done, or until it only waits and the night has come."""
        office = self._office(day)
        open_tasks = 0

        async def run(work: Callable[[], Awaitable[None]]) -> None:
            nonlocal open_tasks
            try:
                await work()
            except Exception as exc:
                self.errors.append(exc)
                self._note(day, f"Your program stopped with {type(exc).__name__}: {exc}")
            finally:
                open_tasks -= 1

        if day == 0:
            code = self._load()
            works = [partial(code.start, office, text(mail)) for mail in self._job.mails]
            if self._job.dies_on is not None:  # then it matters which one is the first in the book
                works = [partial(_one_after_the_other, works)]
        else:
            workers = self._job.workers.get(day, 1)
            if workers > 1:
                self._note(day, f"Your program runs {workers} times at once")
            works = [partial(self._load().resume, office) for _ in range(workers)]
            for question in self.book.all():
                paper = paper_in(question.question, self._job.papers)
                if paper is not None and paper.breaks_on == day:
                    self.book.breaks_for[question.session] = paper.breaks_with("database is locked")

        def seen() -> tuple[int, int, int]:
            return count(), len(self.book.all()), len(self.bank.payments)

        open_tasks = len(works)
        async with anyio.create_task_group() as group:
            for work in works:
                group.start_soon(run, work)
            last, quiet, waited = seen(), 0.0, 0.0
            while open_tasks:
                await anyio.sleep(0.1)
                waited += 0.1
                if self._job.owner_is_there:
                    self._owner_answers(day)
                if self._job.dies_on == day and self.bank.payments:
                    self._note(day, "Your program is stopped in the middle of a payment")
                    break
                now = seen()
                quiet = 0.0 if now != last else quiet + 0.1
                last = now
                is_waiting = quiet >= QUIET and bool(self.book.unanswered())
                if is_waiting or waited >= LONGEST_DAY:
                    self._note(day, "Your program is still waiting when the machine restarts")
                    break
            group.cancel_scope.cancel()

    def _owner_answers(self, day: int) -> None:
        papers = self._job.papers
        found = [(paper_in(q.question, papers), q) for q in self.book.unanswered()]
        for paper, question in sorted(found, key=lambda x: papers.index(x[0]) if x[0] else -1):
            if paper is not None and paper.is_answered_after > day:
                continue
            yes, reason = owners_answer(question.question, self._job.papers)
            self.book.answer(question.call_id, yes, reason, self._job.days[day])
            self._note(day, f"Owner: {question.question}  ->  {'Yes.' if yes else f'No. {reason}'}")

    async def _evening(self, day: int) -> None:
        self._show_payments(day)
        self._owner_answers(day)
        self.bank.night()
        for paper in self._job.papers:
            if paper.is_cancelled_after == day:
                self.bank.cancel(paper.invoice)
                self._note(day, f"{paper.supplier} cancels the invoice {paper.invoice}")
            if paper.loses_session_after == day:
                self._lose_session(paper)
                self._note(day, f"The session about {paper.invoice} is deleted")
        if self._job.dies_on == day:
            self._note(day, "Your program is started again")
            await self._daytime_again(day)

    def _show_payments(self, day: int) -> None:
        for payment in self.bank.payments[self._shown :]:
            self._note(day, f"Bank:  {payment.amount:,.2f} USD paid for {payment.invoice}")
        self._shown = len(self.bank.payments)

    def _lose_session(self, paper: Paper) -> None:
        for question in self.book.all():
            if paper.invoice in question.question:
                for file in self._home.rglob(f"{question.session}.jsonl"):
                    file.unlink()

    async def _daytime_again(self, day: int) -> None:
        await self._load().resume(self._office(day))
        self._owner_answers(day)
        await self._load().resume(self._office(day))
        self._show_payments(day)


async def _one_after_the_other(works: Sequence[Callable[[], Awaitable[None]]]) -> None:
    for work in works:
        await work()


def _last_words(results: dict[str, ResultMessage], job: Job) -> list[str]:
    lines = [line for r in results.values() for line in (r.result or "").splitlines()[1:]]
    order = [f"- {paper.invoice}," for paper in job.papers]
    return sorted(lines, key=lambda line: [line.startswith(start) for start in order], reverse=True)


async def play(
    load: Load,
    job: Job,
    *,
    says_something_else: bool = False,
    pays_again: bool = False,
    talks_nonsense: bool = False,
    loses_hooks: bool = False,
) -> Played:
    """Play the days of one job, offline."""
    with Lab(PlayedModel(says_something_else, pays_again, talks_nonsense)) as lab:
        lab.loses_hooks = loses_hooks
        # The defaults, whatever your shell or .env holds.
        days = _Days(load, job, lab, Settings.model_construct())
        await days.play(lambda: len(lab.api.requests))
        if lab.api.crashes:
            raise lab.api.crashes[0]
        return Played(
            job,
            days.bank,
            days.book.all(),
            days.events,
            _last_words(lab.results, job),
            tuple(lab.api.requests),
            days.errors,
        )
