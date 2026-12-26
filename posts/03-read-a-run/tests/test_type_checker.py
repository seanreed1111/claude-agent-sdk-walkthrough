"""mypy finds two of the flaws in ``flawed.py``. The rest are valid Python and valid types."""

from __future__ import annotations

import re
from pathlib import Path

from mypy import api

FLAWED = Path(__file__).parents[1] / "src" / "read_a_run" / "flawed.py"


def test_what_mypy_says_about_the_flawed_script() -> None:
    out, _, _ = api.run(
        ["--config-file=", "--no-incremental", "--follow-imports=silent", str(FLAWED)]
    )
    assert re.findall(r"error: (.*?)  \[", out) == [
        'Argument "disallowed_tools" to "ClaudeAgentOptions" has incompatible type "str"; '
        'expected "list[str]"',
        'List item 0 has incompatible type "dict[str, Sequence[object]]"; expected "HookMatcher"',
    ]
