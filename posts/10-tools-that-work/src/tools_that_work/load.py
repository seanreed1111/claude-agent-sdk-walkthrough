"""Loads your tools from a file, so that your copy and the answers are run the same way."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import cast

from tools_that_work.agent import MakeServer

ANSWERS = Path(__file__).parent / "answers"
FURTHER = Path(__file__).parent / "further"
LAST_STEP = 6


def answer(step: int) -> Path:
    return ANSWERS / f"step_{step}.py"


def further(step: int) -> Path:
    """What the blog post adds after the lesson."""
    return FURTHER / f"step_{step}.py"


def load_tools(path: Path) -> MakeServer:
    name = f"tools_{abs(hash(path))}"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"{path} is not a Python file")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # Pydantic looks up the types of a model in its module
    spec.loader.exec_module(module)
    return cast(MakeServer, module.rooms_server)
