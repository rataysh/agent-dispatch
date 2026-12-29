#!/usr/bin/env python3
"""Settings of this workshop on top of the shared ones: its own hooks, bans and permissions live in ``hub-settings.json``.

    {"chat": {"permissions": {…}, "hooks": {…}}, "agents": {"hooks": {…}}}

- ``chat`` + chat-settings.json (next to this file) = ``.claude/settings.json``: a chat in the hub root loads only that
  file, so it is written by this script and never by hand;
- ``autoCompactWindow`` (tokens, from 100000) may stand in both: when the chat or the agent compacts by itself;
- ``agents`` is added by ``dispatch start`` to agent-settings.json (the same for every run).
Own settings only add: nothing shared can be removed or changed here. A damaged file is an error, not "no own settings".

    python3 tools/dispatch/own_settings.py           # write .claude/settings.json
    python3 tools/dispatch/own_settings.py --check   # exit 1 if it differs
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

HUB = Path(__file__).resolve().parents[2]
FILE = "hub-settings.json"
SHARED = "tools/dispatch/chat-settings.json"
CHAT = ".claude/settings.json"
WINDOW = "autoCompactWindow"
IDLE = ("CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS", "100000")  # Claude Code 2.1.290 or later; 100000 is the lowest it takes, its own default is 200000


class Broken(ValueError):
    """The settings file cannot be used; the text says why."""


def idle_compaction(run: dict) -> dict[str, str]:
    """The variable for the start of a Claude agent: a talk that waits is compacted before its prompt cache expires. Waking a cold one writes all of it to the
    cache again. The person's own number stays; the terminal starts from a clean environment, so it is passed on by name."""
    return {IDLE[0]: os.environ.get(IDLE[0]) or IDLE[1]} if run.get("agent", "claude") == "claude" else {}


def load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Broken(f"{path}: {e}") from e
    if not isinstance(data, dict):
        raise Broken(f"{path}: an object is needed")
    return data


def add(data: dict, extra: dict, where: str) -> None:
    """Hooks and permission rules of ``extra`` go after those of ``data``."""
    if set(extra) - {"hooks", "permissions", WINDOW}:
        raise Broken(f"{where}: only hooks, permissions and {WINDOW}")
    if WINDOW in extra:
        if type(extra[WINDOW]) is not int or extra[WINDOW] < 100_000:
            raise Broken(f"{where}: {WINDOW} is a number of tokens from 100000")
        data[WINDOW] = extra[WINDOW]
    for part in ("hooks", "permissions"):
        more = extra.get(part) or {}
        if not isinstance(more, dict) or any(not isinstance(v, list) for v in more.values()):
            raise Broken(f"{where}: {part} is an object with lists")
        for key, items in more.items():
            data.setdefault(part, {}).setdefault(key, []).extend(items)


def own(hub: Path, who: str) -> dict:
    """Own part for ``chat`` or ``agents``; no file — nothing."""
    path = Path(hub) / FILE
    if not path.exists():
        return {}
    data = load(path)
    if set(data) - {"chat", "agents"} or any(not isinstance(v, dict) for v in data.values()):
        raise Broken(f"{path}: objects chat and agents are needed")
    return data.get(who, {})


def chat(hub: Path = HUB) -> str:
    data = load(Path(hub) / SHARED)
    add(data, own(hub, "chat"), FILE)
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str]) -> int:
    path = HUB / CHAT
    try:
        text = chat()
    except Broken as e:
        print(f"own_settings: {e}", file=sys.stderr)
        return 1
    if argv == ["--check"]:
        same = path.is_file() and path.read_text(encoding="utf-8") == text
        print(f"{CHAT}: " + ("up to date" if same else "differs — python3 tools/dispatch/own_settings.py"))
        return 0 if same else 1
    if argv:
        print("own_settings: only --check", file=sys.stderr)
        return 2
    path.write_text(text, encoding="utf-8")
    print(f"written {CHAT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
