"""Loads your file, so that your copy and the answers are run the same way.

Every call makes a new module. That's how the lab plays a restart: what was in a variable is gone.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import cast

from approvals_that_wait.agent import Approvals

ANSWERS = Path(__file__).parent / "answers"
LAST_STEP = 6


def answer(step: int) -> Path:
    return ANSWERS / f"step_{step}.py"


def load_approvals(path: Path) -> Approvals:
    spec = importlib.util.spec_from_file_location("your_approvals", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"{path} is not a Python file")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for name in ("start", "resume"):
        if not callable(getattr(module, name, None)):
            raise ImportError(f"it has no function {name}")
    return cast(Approvals, module)
