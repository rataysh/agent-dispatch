#!/usr/bin/env python3
"""The workshop's name and its paths, in one place. `hub.json` in the root sets them; without it, the name of the core.

    {"name": "my-hub", "state": "~/.local/state/my-hub", "copies": "~/agent-copies/my-hub"}

Nothing is required: `state` and `copies` follow from `name`; `places` — descriptions of publishing places (places.py), `words` — words of other languages (speech.py). The variables `UML_STATE` and `UML_WORKTREES` win over the file.
A broken `hub.json` is an error, not the default: otherwise the dispatcher would silently open another, empty state folder.

    python3 tools/dispatch/workshop.py            # everything, as lines "key: value"
    python3 tools/dispatch/workshop.py state      # one value
"""
from __future__ import annotations

import json
import os
import re
import stat
import sys
from pathlib import Path

BASE = "agent-dispatch"  # the name of the core; it is nowhere else in the code
HUB = Path(__file__).resolve().parents[2]
FILE = "hub.json"
KEYS = ("name", "state", "copies", "places", "words", "terminals")  # terminals — from earlier versions: only "own", it changes nothing
NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,62}")


class Broken(ValueError):
    """hub.json is broken."""


def parse(text: str) -> dict:
    try:
        data = json.loads(text)
    except ValueError as e:
        raise Broken(f"{FILE}: {e}") from e
    if not isinstance(data, dict) or set(data) - set(KEYS):
        raise Broken(f"{FILE}: an object is needed with the keys {', '.join(KEYS)}")
    if not isinstance(data.get("name", BASE), str) or not NAME.fullmatch(data.get("name", BASE)):
        raise Broken(f"{FILE}: name — lowercase Latin letters, digits, dot, _ and -")
    if any(not isinstance(data.get(k, "~"), str) or not data.get(k, "~").startswith(("~", "/")) for k in ("state", "copies")):
        raise Broken(f"{FILE}: state and copies — a full path or a path from ~")
    if data.get("terminals", "own") != "own":
        raise Broken(f"{FILE}: terminals — agents work only in the workshop's own terminals now; remove this line")
    for key in ("places", "words"):
        paths = data.get(key, [])
        if not isinstance(paths, list) or any(not isinstance(p, str) or not p or p.startswith(("/", "~")) or ".." in p.split("/") for p in paths):
            raise Broken(f"{FILE}: {key} — a list of paths from the root")
    return data


def config(hub: Path | None = None) -> dict:
    path = Path(hub or HUB) / FILE
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as e:
        raise Broken(f"{FILE}: {e}") from e
    return parse(text)


def name(hub: Path | None = None) -> str:
    return config(hub).get("name", BASE)


def state_dir(env=None, hub: Path | None = None) -> Path:
    """The dispatcher's state folder, outside git."""
    env = os.environ if env is None else env
    return Path(env.get("UML_STATE") or config(hub).get("state") or f"~/.local/state/{name(hub)}").expanduser()


def copies_dir(env=None, hub: Path | None = None) -> Path:
    """The folder of the agents' sparse copies."""
    env = os.environ if env is None else env
    return Path(env.get("UML_WORKTREES") or config(hub).get("copies") or f"~/agent-copies/{name(hub)}").expanduser()


def copies_dirs(env=None, hub: Path | None = None) -> list[Path]:
    """The folder of copies and the ones used before it: the records of runs remember them, so old copies are not lost after a move."""
    out = [copies_dir(env, hub)]
    for card in sorted((state_dir(env, hub) / "runs").glob("*.json")):
        try:
            run = json.loads(card.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(run, dict) and isinstance(run.get("worktree"), str) and not run.get("main_copy"):
            out.append(Path(run["worktree"]).expanduser().parent)
    return list(dict.fromkeys(out))


def private(folder: Path) -> Path:
    """A folder for its own user only: state holds briefs and the owner's words, copies hold code. Our own is closed; one that others
    may open, behind a link or not ours, is left as it is and refused."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    st = folder.lstat()
    if stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and st.st_mode & 0o077:
        folder.chmod(0o700)
    st = folder.stat()
    if st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise Broken(f"{folder} ({os.path.realpath(folder)}) is open to other users of this computer, and it holds code and your words. Close it yourself "
                     f"(chmod 700) or name another folder in {FILE}")
    return folder


def main_copy(hub: Path | None = None) -> Path:
    """The main copy: in a worktree `.git` is a file that points into its folder .git/worktrees/<name>."""
    hub = Path(hub or HUB)
    git = hub / ".git"
    if git.is_file():
        folder = git.read_text(encoding="utf-8").strip().removeprefix("gitdir:").strip()
        common = Path(os.path.normpath(hub / folder)).parent.parent
        if common.name == ".git":
            return common.parent
    return hub


def main(argv: list[str]) -> int:
    values = {"name": name, "state": state_dir, "copies": copies_dir, "main": main_copy}
    if argv and argv[0] not in values:
        print(f"workshop: one of {', '.join(values)}", file=sys.stderr)
        return 2
    try:
        print(values[argv[0]]() if argv else "\n".join(f"{k}: {f()}" for k, f in values.items()))
    except Broken as e:
        print(f"workshop: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
