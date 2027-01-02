"""The fixed parts that the learner builds on."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from approvals_that_wait.bank import InMemoryBank, Invoice
from approvals_that_wait.book import SqliteBook

DAY = date(2027, 3, 1)


@pytest.fixture
def book(tmp_path: Path) -> SqliteBook:
    book = SqliteBook(tmp_path / "book.sqlite")
    book.ask("call-1", "session", "Pay?", DAY)
    return book


def test_a_question_is_still_there_for_the_next_program(book: SqliteBook, tmp_path: Path) -> None:
    later = SqliteBook(tmp_path / "book.sqlite")
    (found,) = later.unanswered()
    assert (found.call_id, found.session, found.answer) == ("call-1", "session", None)
    later.answer("call-1", yes=False, reason="No.", on=DAY)
    request = book.find("call-1")
    assert request is not None and request.answer is False and request.reason == "No."
    assert request.answered_on == DAY


def test_asking_twice_keeps_the_first_question_and_its_answer(book: SqliteBook) -> None:
    book.answer("call-1", yes=True, reason="", on=DAY)
    book.ask("call-1", "session", "Something else?", DAY)
    (request,) = book.all()
    assert request.question == "Pay?" and request.answer is True


def test_only_the_first_one_can_take_it(book: SqliteBook, tmp_path: Path) -> None:
    book.answer("call-1", yes=True, reason="", on=DAY)
    other = SqliteBook(tmp_path / "book.sqlite")
    assert [book.take("call-1"), other.take("call-1")] == [True, False]
    assert other.answered() == []
    book.release("call-1")
    assert other.take("call-1")
    other.close("call-1")
    assert not book.take("call-1") and book.answered() == []


def test_the_last_question_of_a_session(book: SqliteBook) -> None:
    book.ask("call-2", "session", "And this?", DAY)
    last = book.last_in("session")
    assert last is not None and last.call_id == "call-2"
    assert book.last_in("another") is None and book.find("another") is None


def test_it_can_break_once(book: SqliteBook) -> None:
    book.breaks_for["session"] = sqlite3.OperationalError("database is locked")
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        book.find("call-1")
    assert book.find("call-1") is not None


@pytest.mark.anyio
async def test_the_bank_pays_twice_and_updates_its_list_at_night() -> None:
    bank = InMemoryBank([Invoice("A-1", "Oak Street")])
    await bank.pay("A-1", 900)
    await bank.pay("A-1", 900)
    invoice = bank.invoice("A-1")
    assert len(bank.payments) == 2 and invoice is not None and invoice.status == "open"
    bank.night()
    invoice = bank.invoice("A-1")
    assert invoice is not None and invoice.status == "paid"
