"""Loads a ``Cleaner`` from a file, so that your copy and the answers are run the same way."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import cast

from long_runs.lab import MakeCleaner

ANSWERS = Path(__file__).parent / "answers"
LAST_STEP = 6


def answer(step: int) -> Path:
    return ANSWERS / f"step_{step}.py"


def load_cleaner(path: Path) -> MakeCleaner:
    spec = importlib.util.spec_from_file_location(f"cleaner_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"{path} is not a Python file")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast(MakeCleaner, module.Cleaner)
