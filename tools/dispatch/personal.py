"""The person's own folder: how a chat finds it and what of it goes into the engine (engine.py)."""
from __future__ import annotations

import os
from pathlib import Path

import workshop

TEXTS = (".md", ".json")
FOLDERS = ("projects", "docs", "words", "places")
FILES = ("repos.json", "hub-settings.json")
CODE = {"stacks": "stacks", "tools": "tools", "hooks": ".claude/hooks", "skills": ".claude/skills",  # the person's own code for agents: folder here → place in the engine
        ".claude/skills": ".claude/skills", ".claude/agents": ".claude/agents"}  # the last two also work in the person's own chat there
CODE_TYPES = (*TEXTS, ".py", ".sh", ".yaml", ".allow")
BIG = 1_000_000


def home_of(cwd) -> Path | None:
    """The personal folder this chat was opened in: the nearest one with hub.json, unless that is a workshop with a dispatcher of its own."""
    here = Path(cwd or "/")
    found = next((p for p in (here, *here.parents) if (p / workshop.FILE).is_file()), None)
    return None if found is None or (found / "tools/dispatch").exists() else found


def settle(cwd) -> Path | None:
    """The chat's own folder names the personal folder and the state; what is set in the environment is stronger (a trial, a test)."""
    home = home_of(cwd)
    if home:
        os.environ.setdefault("AGENT_DISPATCH_HOME", str(home))
        if named := workshop.config(home).get("state"):
            os.environ.setdefault("UML_STATE", str(Path(named).expanduser()))
    return home


def files(home: Path) -> dict[str, Path]:
    """What goes from the personal folder to the engine, place there → file: texts from known places and the person's own stacks, hooks and skills; no links."""
    inside, out = os.path.realpath(home) + os.sep, {}

    def take(path: Path, rel: str, types: tuple[str, ...]) -> None:
        if path.is_file() and not path.is_symlink() and path.suffix in types and path.stat().st_size < BIG and os.path.realpath(path).startswith(inside):
            out[rel] = path

    for name in FILES:
        take(home / name, name, TEXTS)
    for folder, place, types in (*((f, f, TEXTS) for f in FOLDERS), *((f, p, CODE_TYPES) for f, p in CODE.items())):
        for path in sorted((home / folder).rglob("*")) if not (home / folder).is_symlink() else []:
            if "__pycache__" not in path.parts:
                take(path, f"{place}/{path.relative_to(home / folder).as_posix()}", types)
    return out


def settings(home: Path) -> dict:
    """hub.json of the person without `state`: the engine's folder has already decided it."""
    path = home / workshop.FILE
    data = workshop.parse(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return {k: v for k, v in data.items() if k in ("name", "copies", "words", "places")}
