"""The person's own folder: how a chat finds it and what goes into the engine (engine.py): from it and from the tool."""
from __future__ import annotations

import grp
import hashlib
import json
import os
import pwd
import shlex
import sys
import tarfile
from pathlib import Path

import address
import workshop

TEXTS = (".md", ".json")
FOLDERS = ("projects", "docs", "words", "places")
FILES = ("repos.json", "hub-settings.json")
CODE = {"stacks": "stacks", "tools": "tools", "hooks": ".claude/hooks", "skills": ".claude/skills",  # the person's own code for agents: folder here → place in the engine
        ".claude/skills": ".claude/skills", ".claude/agents": ".claude/agents"}  # the last two also work in the person's own chat there
CODE_TYPES = (*TEXTS, ".py", ".sh", ".yaml", ".allow")
BIG = 1_000_000


def old_python(version=None) -> str:
    """'' — this Python will do. macOS brings 3.9: there the chat would be appointed, and then the guards refuse its every command."""
    if tuple(version or sys.version_info)[:2] >= (3, 10) and hasattr(tarfile, "data_filter"):
        return ""
    return (f"This chat is NOT the dispatcher: Python 3.12 or newer is needed, `python3` here is {'.'.join(map(str, tuple(version or sys.version_info)[:3]))} ({sys.executable}). "
            "Tell the person: install it with `brew install python` or from https://www.python.org/downloads/, then open a NEW terminal window (an old one does not see it), "
            "check `python3 --version`, start a new chat there and repeat the command. Do not work around it.")


def not_here(state: Path) -> str:
    """'' — a chat of this computer may be the dispatcher; otherwise why not."""
    if old := old_python():
        return old
    import machines
    return machines.why_no_dispatcher(state)


def home_of(cwd) -> Path | None:
    """The personal folder this chat was opened in: the nearest one with hub.json, unless that is a workshop with a dispatcher of its own."""
    here = Path(cwd or "/")
    found = next((p for p in (here, *here.parents) if (p / workshop.FILE).is_file()), None)
    return None if found is None or (found / "tools/dispatch").exists() else found


def settle(cwd) -> Path | None:
    """The chat's own folder names the personal folder and the state; what is set in the environment is stronger (a trial, a test)."""
    home = home_of(cwd)
    state = own_state(home) if home else None
    if state is None:
        return None
    os.environ.setdefault("AGENT_DISPATCH_HOME", str(home))
    os.environ.setdefault("UML_STATE", str(state))
    return home


def own_state(home: Path) -> Path | None:
    """The state this folder's hub.json names; None — the folder is not the person's own. Code from it runs, and anyone can put a hub.json into
    a repository: so the state is right in ~/.local/state and knows the folder as its own, or the person named it in AGENT_DISPATCH_HOME."""
    base = Path.home() / ".local/state"
    try:
        named = workshop.config(home).get("state") or str(base / f"{workshop.BASE}-plugin")
        state = Path(named).expanduser()
        if state.parent != base or state.name.startswith("."):
            return None
        if os.environ.get("AGENT_DISPATCH_HOME") == str(home):
            return state
        mark = json.loads((state / "core/engine.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, RuntimeError):
        return None
    return state if isinstance(mark, dict) and mark.get("home") == str(home) else None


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


def others_write(st: os.stat_result) -> bool:
    """Somebody else can change it. The user's own group (Linux gives one to everybody) is nobody else."""
    if st.st_uid != os.getuid() or st.st_mode & 0o002:
        return True
    if not st.st_mode & 0o020:
        return False
    try:
        group = grp.getgrgid(st.st_gid)
        return group.gr_name != pwd.getpwuid(os.getuid()).pw_name or bool(set(group.gr_mem) - {group.gr_name})
    except KeyError:
        return True


def open_to_others(home: Path) -> str:
    """Why nothing is taken from this folder: another user can change it, a file the engine takes or a folder on the way. "" — nobody can."""
    taken = [home / workshop.FILE, home / "rules.md", *files(home).values()]
    ways = {p for f in taken for p in (f, *f.parents) if p == home or home in p.parents}
    found = next((p for p in sorted(ways) if p.exists() and others_write(p.stat())), None)
    return found and (f"other users of this computer can change {found}, and agents run code from {home}. Nothing is taken from it. If it is yours, close it: "
                      f"`chmod -R go-w {shlex.quote(str(home))}`; a folder of another user cannot be the personal one") or ""


def why_not(home: Path) -> str:
    """Why nothing is taken from the personal folder; "" — all is well."""
    listed = home / "repos.json"
    key = address.refusal_of_list(listed.read_text(encoding="utf-8", errors="replace")) if listed.is_file() else ""
    return f"{listed}: {key}" if key else open_to_others(home)


def tool(source: Path) -> dict[str, Path]:
    """The files of the tool, place → file."""
    return {p.relative_to(source).as_posix(): p for p in sorted(source.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts and p.relative_to(source).parts[0] != "prebuilt"}


def build_of(source: Path) -> str:
    """A fingerprint of the tool: two builds may carry the same version."""
    total = hashlib.sha256()
    for rel, path in tool(source).items():
        total.update(f"{rel}\0{os.access(path, os.X_OK)}\0".encode() + hashlib.sha256(path.read_bytes()).digest())
    return total.hexdigest()[:16]


def version_of(source: Path) -> str:
    try:
        return json.loads((source.parent / ".claude-plugin/plugin.json").read_text(encoding="utf-8")).get("version", "")
    except (OSError, ValueError):
        return ""


def settings(home: Path) -> dict:
    """hub.json of the person without `state`: the engine's folder has already decided it."""
    path = home / workshop.FILE
    data = workshop.parse(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return {k: v for k, v in data.items() if k in ("name", "copies", "words", "places")}
