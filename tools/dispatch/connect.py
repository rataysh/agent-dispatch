"""`dispatch connect <folder>`: the person's project gets a row in repos.json and a card in the personal folder (engine.py).

A repository with a server — we are a guest in it by default: work leaves as a branch, nothing of ours is added.
An ordinary folder, or git without a server — one agent at a time, a snapshot before the work (plain.py).
Only the personal folder is written; the project is not touched.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import engine
import plain
import repos
import trust
import workshop


class Refused(Exception):
    """A clear reason; nothing is written."""


def out(folder: Path, *args: str) -> str:
    done = repos.git(folder, *args)
    return done.stdout.strip() if done.returncode == 0 else ""


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def trunk(clone: Path) -> str:
    named = out(clone, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").removeprefix("origin/")
    if named:
        return named
    have = [b for b in ("main", "master") if out(clone, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{b}")]
    if not have:
        raise Refused(f"{clone}: it is not clear which branch is the main one: `git -C {clone} remote set-head origin --auto`, then repeat")
    return have[0]


def programs(clone: Path) -> list[str]:
    """Whose agents may see the code: Claude, and Codex if the person has already opened this repository there or connects it from there."""
    return ["claude", *(["codex"] if trust.in_codex(clone) or os.environ.get("CODEX_THREAD_ID") else [])]


def card(name: str, checks: str | None, note: str) -> str:
    value = "none" if checks in (None, "none") else json.dumps(checks, ensure_ascii=False)
    return f"---\npublish: none\nchecks: {value}\n---\n# {name}\n\n{note}\n"


def connect(paths, folder: str, name: str | None = None, own: bool = False, checks: str | None = None) -> list[str]:
    main = workshop.main_copy(paths.hub)
    data = engine.info(main)
    if not data:
        raise Refused(f"this workshop is a repository of its own: write the project in {repos.FILE} (tools/dispatch/README.md)")
    path, home = plain.real(folder), Path(data["home"])
    name = name or slug(path.name)
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", name) or name == "hub":
        raise Refused("a short name for the project is needed: --name <latin letters, digits, dash>")
    table = json.loads((home / repos.FILE).read_text(encoding="utf-8")) if (home / repos.FILE).is_file() else {}
    if any(name in table.get(part, {}) for part in ("projects", "folders")):
        raise Refused(f"project {name} is already in {home / repos.FILE}: change its row there, or give another --name")
    try:
        plain.require_fit(path, paths.state, home, workshop.copies_dir(hub=main))
    except plain.Refused as e:
        raise Refused(str(e)) from e
    top = out(path, "rev-parse", "--show-toplevel")
    url = out(Path(top), "config", "--get", "remote.origin.url") if top else ""
    said = [f"connected: {name} — {path}"]
    if url:
        clone = Path(top)
        if not (clone / ".git").is_dir():
            raise Refused(f"{clone} is an extra working copy of a repository: connect its main copy")
        repo = next((r for r, row in table.get("repos", {}).items() if plain.real(row.get("clone", "/nonexistent")) == clone), None)
        if repo is None:
            repo = next(n for n in (slug(clone.name) or name, name, f"{name}-repo") if n not in table.get("repos", {}))
            main_branch = trunk(clone)
            table.setdefault("repos", {})[repo] = {"url": url, "clone": str(clone), **({"main": main_branch} if main_branch != "main" else {}),
                                                   **({} if own else {"guest": True, "agents": programs(clone)})}
        own = not table["repos"][repo].get("guest")
        table.setdefault("projects", {})[name] = {"repo": repo, "folder": path.relative_to(clone).as_posix()}
        if own:
            said.append(f"its card is {name}'s own PROJECT.md in that repository: `checks` there, committed and pushed")
        else:
            said.append("a repository with a server: agents work in separate copies, `dispatch merge` sends a branch, the person merges it")
        ready = trust.missing(clone)
    else:
        if own:
            raise Refused("--own is for a git repository with a server; this is an ordinary folder")
        table.setdefault("folders", {})[name] = {"path": str(path)}
        said.append("an ordinary folder: one agent at a time, a snapshot before the work, `dispatch undo <run>` brings it back")
        ready = trust.missing(path)
    text = json.dumps(table, ensure_ascii=False, indent=2) + "\n"
    repos.parse(text, main.parent)  # a row the core cannot read is not written
    if not own:
        at = home / "projects" / name / "PROJECT.md"
        if not at.exists():
            engine.put(at, card(name, checks, "What this project is, in a line or two.").encode())
        said.append(f"card: {at}" + ("" if checks else ". There is no check yet: put the command that tests the project into `checks`"))
    engine.put(home / repos.FILE, text.encode())
    engine.sync(main)
    return said + ([f"left to do (for Claude agents): the folder {ready}"] if ready else [])
