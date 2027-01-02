"""Read this list before you load a skill that somebody else wrote."""

from __future__ import annotations

import json
import re
from pathlib import Path

ABOUT_A_PLUGIN = {"name", "description", "version", "author", "license", "homepage", "repository"}
ABOUT_A_SKILL = ("name: ", "description: ")  # the two lines that the model is told
_HEAD = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
_COMMAND = re.compile(r"(?:^|\s)!`([^`]+)`|`{3,}!\s*(.*?)`{3,}", re.MULTILINE | re.DOTALL)
_FILE = re.compile(r'(?:^|\s)@("[^"]+"|\S+)', re.MULTILINE)  # Claude Code puts the file here


def what_it_brings(plugin: Path) -> list[str]:
    """Everything in a plugin that is more than a text for the model."""
    found = []
    for path in sorted(p for p in plugin.rglob("*") if p.is_symlink() or p.is_file()):
        name = path.relative_to(plugin).as_posix()
        if path.is_symlink():
            found.append(f"{name}: a link, so look at what it leads to")
        elif name == ".claude-plugin/plugin.json":
            about = json.loads(path.read_text(encoding="utf-8"))
            found += [f"{name}: {key}" for key in about if key not in ABOUT_A_PLUGIN]
        elif path.name == "SKILL.md" and name.startswith("skills/"):
            found += [f"{name}: {what}" for what in _in_a_skill(path.read_text(encoding="utf-8"))]
        elif name.startswith("skills/"):
            found.append(f"{name}: a file that the skill can send the model to")
        else:
            found.append(f"{name}: not a skill, and Claude Code may use or run it")
    return found


def _in_a_skill(text: str) -> list[str]:
    head = _HEAD.match(text)
    if head is None:
        return ["no head that can be read"]
    more = [line for line in head[1].splitlines() if not line.startswith(ABOUT_A_SKILL)]
    runs = [f"runs {(a or b).strip()}" for a, b in _COMMAND.findall(text)]
    return more + runs + [f"pulls in {path}" for path in _FILE.findall(text)]
