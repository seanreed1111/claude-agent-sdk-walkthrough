"""Turns a project name from a request into a folder, or refuses."""

from __future__ import annotations

from pathlib import Path

from dep_doctor.models import ProjectName, Refused, UserId


def find_project(workspaces: Path, user: UserId, name: ProjectName) -> Path:
    """This user's project folder. The names were checked by Pydantic; this checks the disk."""
    home = workspaces.resolve() / user
    folder = home / name
    # A link could point into another user's folder, so links don't count as projects.
    if not folder.is_dir() or home.is_symlink() or folder.is_symlink():
        raise Refused("not_found", f"you have no project called {name}")
    return folder
