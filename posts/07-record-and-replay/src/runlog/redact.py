"""Takes secrets out of everything before it is written.

It knows the secrets the program hands it, and the shape of some common keys. It can't know a
password that somebody typed into an ordinary file, or half of a key.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from pydantic import SecretStr

MASK = "[REDACTED]"
KEY_SHAPES = re.compile(
    r"sk-ant-[A-Za-z0-9_-]{8,}"
    r"|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|AKIA[0-9A-Z]{16}"
    r"|xox[abprs]-[A-Za-z0-9-]{10,}"
    r"|(?<=://)[^/\s:@]+:[^/\s:@]+(?=@)"
    r"|(?<=[Bb]earer )[A-Za-z0-9._~+/=-]{16,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
    re.DOTALL,
)


class Redactor:
    def __init__(self, secrets: Sequence[SecretStr] = ()) -> None:
        known = {s.get_secret_value() for s in secrets}
        self._known = sorted((s for s in known if len(s) >= 6), key=len, reverse=True)

    def text(self, text: str) -> str:
        # Shapes first: a replay knows them too, but not every secret this program held.
        text = KEY_SHAPES.sub(MASK, text)
        for secret in self._known:
            text = text.replace(secret, MASK)
        return text

    def json(self, value: Any) -> Any:
        """Works on parsed values, because a quote inside a secret looks different in JSON text."""
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            return {self.text(str(key)): self.json(item) for key, item in value.items()}
        if isinstance(value, list | tuple):
            return [self.json(item) for item in value]
        return value
