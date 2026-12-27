from __future__ import annotations

from pathlib import Path

import pytest

from dep_doctor.workspace import ProjectChanged, Workspace


@pytest.fixture
def project(tmp_path: Path) -> Path:
    project = tmp_path / "shop"
    (project / "sub").mkdir(parents=True)
    for name in ("pyproject.toml", "app.py", "sub/mod.py", ".env", ".ENV.local", "prod.env"):
        (project / name).write_text(name)
    (tmp_path / "outside.txt").write_text("secret")
    (project / "notes.txt").symlink_to(project / ".env")
    (project / "linked").symlink_to(tmp_path)
    return project


@pytest.fixture
def workspace(project: Path, tmp_path: Path) -> Workspace:
    return Workspace(project, tmp_path / "work")


def test_secrets_and_links_are_not_copied(workspace: Workspace) -> None:
    assert list(workspace.start) == ["app.py", "pyproject.toml", "sub/mod.py"]
    assert workspace.left_out == [".ENV.local", ".env", "linked", "notes.txt", "prod.env"]
    copied = {p.relative_to(workspace.root).as_posix() for p in workspace.root.rglob("*")}
    assert copied == {"app.py", "pyproject.toml", "sub", "sub/mod.py"}


def test_only_its_own_files_have_a_name(workspace: Workspace, project: Path) -> None:
    assert workspace.name_of("sub/../app.py") == "app.py"
    assert workspace.name_of(str(workspace.root / "sub" / "mod.py")) == "sub/mod.py"
    for path in ("", ".", "sub", "new.py", ".env", "../outside.txt", str(project / "app.py"), "\0"):
        assert workspace.name_of(path) is None


def test_the_state_follows_the_content(workspace: Workspace) -> None:
    before = workspace.state()
    (workspace.root / "app.py").write_text("changed")
    after = workspace.state()
    assert after != before and list(workspace.changed()) == ["app.py"]
    assert "-app.py\n+changed" in workspace.diff()
    (workspace.root / "app.py").write_text("app.py")
    assert workspace.state() == before and not workspace.changed()


def test_deliver_writes_only_what_changed(workspace: Workspace, project: Path) -> None:
    (workspace.root / "app.py").write_text("changed")
    workspace.deliver()
    assert (project / "app.py").read_text() == "changed"
    assert (project / ".env").read_text() == ".env"


def test_deliver_refuses_when_the_project_moved_on(workspace: Workspace, project: Path) -> None:
    (workspace.root / "app.py").write_text("changed")
    (project / "sub" / "mod.py").write_text("edited meanwhile")
    with pytest.raises(ProjectChanged):
        workspace.deliver()
    assert (project / "app.py").read_text() == "app.py"
