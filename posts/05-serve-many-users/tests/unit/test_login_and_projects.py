from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from dep_doctor.login import DemoLogin
from dep_doctor.models import NewConversation, Question, Refused
from dep_doctor.projects import find_project
from tests.fakes import TOKENS

pytestmark = pytest.mark.anyio


async def test_a_token_belongs_to_one_user() -> None:
    login = DemoLogin({user: SecretStr(token) for user, token in TOKENS.items()})
    assert await login.user(TOKENS["alice"]) == "alice"
    assert await login.user(TOKENS["bob"]) == "bob"
    for wrong in ("", "alice", TOKENS["alice"] + "x", "\xfc"):
        assert await login.user(wrong) is None


def test_projects_are_folders_of_that_user(tmp_path: Path) -> None:
    (tmp_path / "alice" / "shop").mkdir(parents=True)
    (tmp_path / "bob" / "blog").mkdir(parents=True)
    (tmp_path / "alice" / "stolen").symlink_to(tmp_path / "bob" / "blog")
    (tmp_path / "carol").symlink_to(tmp_path / "bob")
    (tmp_path / "alice" / "file").touch()
    assert find_project(tmp_path, "alice", "shop") == tmp_path.resolve() / "alice" / "shop"
    for user, name in (
        ("alice", "blog"),
        ("alice", "stolen"),
        ("alice", "file"),
        ("carol", "blog"),
        ("dave", "shop"),
    ):
        with pytest.raises(Refused) as caught:
            find_project(tmp_path, user, name)
        assert caught.value.refusal.kind == "not_found"


@pytest.mark.parametrize("name", ["", ".", "..", "a/b", "a\\b", "Shop", ".env", "-x", "a" * 65])
def test_names_that_are_no_names(name: str) -> None:
    with pytest.raises(ValidationError):
        NewConversation(project=name)


def test_a_request_cannot_say_who_it_is_from() -> None:
    with pytest.raises(ValidationError, match="user"):
        Question.model_validate({"text": "hi", "user": "bob"})
