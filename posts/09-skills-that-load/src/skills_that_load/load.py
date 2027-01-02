"""Loads an ``Agent`` from a folder, so that your copy and the answers are run the same way."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import cast

from skills_that_load.lab import MakeAgent

ANSWERS = Path(__file__).parent / "answers"
LAST_STEP = 6
FURTHER = Path(__file__).parent / "further"  # steps 7 and 8, for the blog post
PARCELS_PLUGIN = FURTHER / "parcels_plugin"  # somebody else's, and it brings more than a skill


def answer(step: int) -> Path:
    return ANSWERS / f"step_{step}"


def further(step: int) -> Path:
    return FURTHER / f"step_{step}"


def load_agent(folder: Path) -> MakeAgent:
    path = folder / "agent.py"
    spec = importlib.util.spec_from_file_location(f"agent_{folder.name}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"{path} is not a Python file")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast(MakeAgent, module.Agent)
