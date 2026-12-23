"""What a technology leaves in a project: `stacks/<stack>/stack.json`, optional. Read by worktree, worktree-gc, repo-hygiene.

    {"marker": "Settings",                       a project of this stack has this folder
     "generated": ["Cache"],                     its folders that never come into a light copy
     "cache": ["Cache"],                         its folders one command makes again: they go with the copy
     "note": {"file": ".note", "text": "…"},     a reminder in the root of a light copy
     "junk": [{"glob": "Scenes/Tmp*", "why": "…"}]}   files that have no place in git

Every key but `marker` may be left out. A damaged file is Damaged, never "no such stack".
"""
from __future__ import annotations

import json
from pathlib import Path

NAME = "stack.json"
LISTS = ("generated", "cache", "junk")


class Damaged(ValueError):
    """stack.json cannot be used; the text says why."""


def parse(path: str, text: str) -> dict:
    try:
        data = json.loads(text)
    except ValueError as e:
        raise Damaged(f"{path}: {e}") from e
    if not isinstance(data, dict) or set(data) - {"marker", "note", *LISTS} or not isinstance(data.get("marker"), str) or not data["marker"]:
        raise Damaged(f"{path}: an object with marker is needed; it may also have note, {', '.join(LISTS)}")
    folders = [*data.get("generated", []), *data.get("cache", [])] if all(isinstance(data.get(k, []), list) for k in LISTS) else [None]
    if any(not isinstance(f, str) or not f or "/" in f for f in folders):
        raise Damaged(f"{path}: generated and cache are lists of folder names")
    if any(not isinstance(j, dict) or set(j) != {"glob", "why"} for j in data.get("junk", [])):
        raise Damaged(f"{path}: junk is a list of objects with glob and why")
    if "note" in data and (not isinstance(data["note"], dict) or set(data["note"]) != {"file", "text"} or any(not isinstance(v, str) for v in data["note"].values())
                           or data["note"]["file"] in ("", ".", "..") or "/" in data["note"]["file"]):
        raise Damaged(f"{path}: note is an object with file and text")
    return {**{k: [] for k in LISTS}, **data}


def on_disk(hub: Path) -> list[dict]:
    return [parse(str(p), p.read_text(encoding="utf-8")) for p in sorted(Path(hub).glob(f"stacks/*/{NAME}"))]
