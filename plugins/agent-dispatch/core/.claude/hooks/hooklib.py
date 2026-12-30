"""Shared helpers of the hub hooks: who is calling, answers, project card, shell command parsing.

Roles (tools/dispatch/CONTRACT.md): ``UML_ROLE`` = lead | worker | research for agents started by
tools/dispatch/dispatch; the dispatcher is the chat named in ``$UML_STATE/dispatcher.json``.
Every other chat has no role, and the role hooks stay silent for it. Not a hook itself.
A guard that fails denies the call of an agent or the dispatcher: a broken guard must not look like a permission.
"""
from __future__ import annotations  # the file must load on an old Python to say that it is old

import fnmatch
import json
import os
from pathlib import Path
import re
import sys

HUB = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(HUB / "tools" / "dispatch"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from shell_lines import (  # noqa: E402,F401  the guards take them from here
    ASSIGN, CUT, HEREDOC, PREFIXES, Quoted, REDIRECT, SHELLS, commands, linked, no_redirects, strip_heredocs)
from touched import covers, operands, paths, touched, writes_to  # noqa: E402,F401
import workshop  # noqa: E402  name and paths of the hub

AGENT_ROLES = ("lead", "worker", "research")


def state_dir(env=None) -> Path:
    return workshop.state_dir(env)


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def role(data: dict, env=None) -> str | None:
    """'lead' | 'worker' | 'research' | 'dispatcher' | None (an ordinary chat)."""
    env = os.environ if env is None else env
    if env.get("UML_ROLE"):
        return env["UML_ROLE"] if env["UML_ROLE"] in AGENT_ROLES else None
    named = read_json(state_dir(env) / "dispatcher.json")
    sid = data.get("session_id")
    if sid and isinstance(named, dict) and named.get("session_id") == sid:
        return "dispatcher"
    return None


def deny(hook: str, reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": f"[{hook}] {reason}"}}))  # ASCII: a broken letter in the reason must not lift the denial


PROTECTED = ("runs", "settings", "locks", "asks.json", "requests.json", "dispatcher.json", "validation",
             "core", "snapshots", "off", "page", "terms", "sent", "watcher.json", "watch-seen.json", "codex-wake.json",
             "cleanup.json", "kept", "own-work", "asks.lock", "requests.lock", "merge.lock", "watch.lock", "main-copy.lock",
             "turns", "queue", "heat", "heavy", "machine.json", "machines", "assist", "files", "helper.json", "helper-left.json", "core.unfinished")  # written only by dispatch
PER_RUN = ("briefs", "status", "reports", "plans")  # <run>.md of another run is that agent's; other files there (a picture for a report) are anybody's
MERGES = re.compile(r"merge(?:-.*)?\.lock")  # merge-<repository>.lock
RUN_NAME = re.compile(r"[\w-]+-\d{4}-\d{6}")
NOT_YOURS = ("do not write it: {} in the state folder is written only by dispatch itself (validation — by a verification subagent); "
             "an agent must not give itself consents, runs or a check")
OF_ANOTHER = "do not write it: {} in the state folder belongs to another agent. Your own files there carry the name of your run; a folder of a shared name is free"


def not_yours(part: str) -> str:
    return (OF_ANOTHER if "/" in part and part.split("/")[0] not in PROTECTED else NOT_YOURS).format(part)


def protected(path: Path, data: dict, env=None) -> str | None:
    """'runs' — the path lies in a part of $UML_STATE that agents do not write. The verifier is a subagent: it has agent_id.
    A name with * may be any of them; '.' — the state folder itself."""
    env = os.environ if env is None else env
    state = Path(os.path.realpath(state_dir(env)))
    if path == state:
        return "."
    part = path.relative_to(state).parts if state in path.parents else ()
    if not part:
        return None
    hit = next((n for n in PROTECTED if fnmatch.fnmatchcase(n, part[0])), None) or (part[0] if MERGES.fullmatch(part[0]) else None)
    if hit and not (hit == "validation" and data.get("agent_id")):
        return hit
    folder = next((n for n in PER_RUN if fnmatch.fnmatchcase(n, part[0])), None)
    if folder and len(part) < 2:
        return folder  # rm -rf status
    if not folder:
        return next((at_work(state, *part[:i + 1], env=env) for i, n in enumerate(part) if i and RUN_NAME.fullmatch(n) and at_work(state, *part[:i + 1], env=env)), None)
    mine = env.get("UML_RUN") if folder != "briefs" else None  # its own brief is the task: not for the agent to change
    return next((f"{folder}/{p.stem}.md" for p in (state / "runs").glob("*.json") if p.stem != mine and fnmatch.fnmatchcase(f"{p.stem}.md", part[1])), None) if folder else None


def at_work(state: Path, *part: str, env) -> str | None:
    """'media/web-1226-101010' — a folder named after another agent that works now; its own and its workers' are not."""
    run = read_json(state / "runs" / f"{part[-1]}.json")
    mine = env.get("UML_RUN")
    if not mine or not isinstance(run, dict) or run.get("state") not in ("starting", "running") or mine in (part[-1], run.get("parent")):
        return None
    return f"{'/'.join(part)} (that agent works now)"


def above_work(path: Path, env=None) -> str | None:
    """The folder of a working agent that goes away together with this path."""
    env = os.environ if env is None else env
    state = Path(os.path.realpath(state_dir(env)))
    if state not in path.parents or not env.get("UML_RUN"):
        return None
    for folder in state.glob("*/*"):
        if RUN_NAME.fullmatch(folder.name) and covers(path, folder, deep=True) and (found := at_work(state, folder.parent.name, folder.name, env=env)):
            return found
    return None


def taken_away(path: Path, env=None) -> bool:
    """rm, mv of the state folder itself or of what holds it; the path may be a mask."""
    return covers(path, state := Path(os.path.realpath(state_dir(env))), deep=True) and len(path.parts) <= len(state.parts)


def closed_write(argv: list[str], cwd: Path, data: dict) -> str | None:
    """The part of the state folder this command writes or takes away, though only dispatch does; "everything" — the whole of it."""
    for path, gone in touched(argv, cwd):
        if gone and taken_away(path):
            return "everything"
        if (part := protected(path, data)) and not (part in PER_RUN and os.path.basename(argv[0]) == "mkdir"):
            return "everything" if part == "." else part
        if gone and (os.path.basename(argv[0]) != "rm" or any(re.fullmatch(r"-[A-Za-z]*[rR][A-Za-z]*|--recursive", a) for a in argv[1:])) and (part := above_work(path)):
            return part
    return None


def failed(hook: str, data, why: str) -> None:
    """The guard did not work: no for an agent and the dispatcher, a warning for an ordinary chat."""
    if role(data if isinstance(data, dict) else {}):
        deny(hook, f"the guard failed, so the call is denied: {why}. Repeat it; if that does not help, repair the guard, do not bypass it")
    else:
        print(f"[{hook}] check skipped: {why}", file=sys.stderr)


def require_python(version=sys.version_info) -> None:
    """The guards need 3.10. macOS brings 3.9, where they would die, and a dead guard forbids nothing."""
    if version >= (3, 10):
        return
    try:
        data = json.load(sys.stdin)
    except ValueError:
        data = {}
    why = "Python 3.10 or newer is needed, this is {}.{} ({})".format(*version[:2], sys.executable)
    if isinstance(data, dict) and data.get("tool_name"):
        failed(Path(sys.argv[0]).stem, data, why)
    else:
        print(f"[hooks] {why}", file=sys.stderr)
    sys.exit(0)


def as_bash(data):
    """Monitor runs its command in the same shell as Bash: for the guards it is Bash."""
    return {**data, "tool_name": "Bash"} if isinstance(data, dict) and data.get("tool_name") == "Monitor" else data


def run_hook(hook: str, decide) -> int:
    """stdin JSON → decide(data) → reason to deny or None. Any error: failed()."""
    data = None
    try:
        data = as_bash(json.load(sys.stdin))
        reason = decide(data) if isinstance(data, dict) else None
        if reason:
            deny(hook, reason)
    except Exception as e:  # noqa: BLE001
        failed(hook, data, f"{type(e).__name__}: {e}")
    return 0


def edit_path(data: dict) -> Path | None:
    """Real path of the file a Write/Edit/MultiEdit/NotebookEdit call changes."""
    inp = data.get("tool_input") or {}
    raw = inp.get("file_path") or inp.get("notebook_path")
    if not isinstance(raw, str) or not raw:
        return None
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path(data.get("cwd") or os.getcwd()) / path
    return Path(os.path.realpath(path))


def hub_relative(path: Path) -> str | None:
    """Path inside whichever checkout of the hub holds it ('projects/demo-a/src/a.js'), or None."""
    for parent in path.parents:
        if (parent / "tools" / "dispatch" / "dispatch").is_file():
            for up in (parent, *parent.parents):  # <copy>/repos/<repo>/…: a repository with such a file too is still inside the copy
                if up.parent.name == "repos" and (up.parents[1] / "tools" / "dispatch" / "dispatch").is_file():
                    parent = up.parents[1]
                    break
            return path.relative_to(parent).as_posix()
    return None


def repo_mount(env) -> str | None:
    """'repos/<name>' of a run whose project lives in another repository (UML_REPO), or None. As dispatch wrote it, links not followed."""
    if not env.get("UML_REPO"):
        return None
    return Path(env["UML_REPO"]).relative_to(env["UML_HUB"]).as_posix()


SET = re.compile(r"(?:^|[\s;&|(])([A-Za-z_]\w*)=('[^']*'|\"[^\"]*\"|[^\s;&|'\"]+)")


def with_values(data: dict) -> dict:
    """The same call with $NAME replaced by what the line itself gives it: S=…/studio.py; python3 $S draft."""
    cmd = (data.get("tool_input") or {}).get("command")
    if not isinstance(cmd, str) or "$" not in cmd:
        return data
    known = {}
    for name, val in SET.findall(cmd):
        if val[0] not in "'\"" and val.count("(") != val.count(")"):  # N=$(dispatch request …) is cut at the space: not a value
            continue
        if val.startswith("$(mktemp"):  # one file, though the name is not known: $T stays $T
            continue
        if val[0] != "'":  # T=$S/try after S=/tmp/a
            val = re.sub(r"\$(?:\{(\w+)\}|(\w+))", lambda m: known.get(m[1] or m[2], m[0]), val)
        val = known[name] = val.strip("'\"")
        cmd = re.sub(r"\$(?:\{%s\}|%s(?!\w))" % (name, name), lambda _: val, cmd)
    return {**data, "tool_input": {**data["tool_input"], "command": cmd}}


def bash_commands(data: dict, scripts: bool = True) -> list[tuple[list[str], Path]]:
    if data.get("tool_name") != "Bash":
        return []
    cmd = (data.get("tool_input") or {}).get("command")
    return commands(cmd, data.get("cwd") or os.getcwd(), scripts) if isinstance(cmd, str) else []


require_python()
