"""Shared helpers of the hub hooks: who is calling, answers, project card, shell command parsing.

Roles (tools/dispatch/CONTRACT.md): ``UML_ROLE`` = lead | worker | research for agents started by
tools/dispatch/dispatch; the dispatcher is the chat named in ``$UML_STATE/dispatcher.json``.
Every other chat has no role, and the role hooks stay silent for it. Not a hook itself.
A guard that fails denies the call of an agent or the dispatcher: a broken guard must not look like a permission.
"""
from __future__ import annotations  # the file must load on an old Python to say that it is old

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
             "core", "snapshots", "off", "page", "terms", "sent", "watcher.json", "watch-seen.json", "codex-wake.json")  # written only by dispatch
NOT_YOURS = ("do not write it: {} in the state folder is written only by dispatch itself (validation — by a verification subagent); "
             "an agent must not give itself consents, runs or a check")


def protected(path: Path, data: dict, env=None) -> str | None:
    """'runs' — the path lies in a part of $UML_STATE that agents do not write. The verifier is a subagent: it has agent_id."""
    state = Path(os.path.realpath(state_dir(env)))
    part = path.relative_to(state).parts[:1] if state in path.parents else ()
    return part[0] if part and part[0] in PROTECTED and not (part[0] == "validation" and data.get("agent_id")) else None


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


def run_hook(hook: str, decide) -> int:
    """stdin JSON → decide(data) → reason to deny or None. Any error: failed()."""
    data = None
    try:
        data = json.load(sys.stdin)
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
    for name, val in SET.findall(cmd):
        if val[0] not in "'\"" and val.count("(") != val.count(")"):  # N=$(dispatch request …) is cut at the space: not a value
            continue
        val = val.strip("'\"")
        cmd = re.sub(r"\$(?:\{%s\}|%s(?!\w))" % (name, name), lambda _: val, cmd)
    return {**data, "tool_input": {**data["tool_input"], "command": cmd}}


def bash_commands(data: dict) -> list[tuple[list[str], Path]]:
    if data.get("tool_name") != "Bash":
        return []
    cmd = (data.get("tool_input") or {}).get("command")
    return commands(cmd, data.get("cwd") or os.getcwd()) if isinstance(cmd, str) else []


WRITERS = ("tee", "sed", "rm", "mv", "cp", "ln", "install", "touch", "chmod", "truncate", "dd", "rsync", "mkdir")
LAST_ONLY = ("cp", "ln", "install", "rsync")  # the last word is where they write


def writes_to(argv: list[str]) -> list[str]:
    """Paths a simple command writes: > file, and the arguments of WRITERS."""
    out, args, name, skip = [], [], os.path.basename(argv[0]), False
    into = False  # the folder is named by -t, the other words are what is taken
    script = name == "sed"  # its first word is a script, unless -e or -f gave one
    for i, word in enumerate(argv):
        if skip:
            skip = False
            continue
        m = None if isinstance(word, Quoted) else re.match(r"[^>]*?>{1,2}([&|]?)(.*)$", word, re.S)
        if m:
            if not (m[1] == "&" and re.fullmatch(r"\d+-?|-", m[2])):  # 2>&1 copies a stream, it is not a file
                out.append(m[2] or (argv[i + 1] if i + 1 < len(argv) else ""))
            skip = not m[2]
        elif not i:  # the name of the command; `> file` alone has none
            continue
        elif name in ("cp", "mv", "ln", "install") and (t := re.fullmatch(r"(?:-[A-Za-z]*t|--target-directory)(?:=(.*))?", word)):
            out.append(t[1] or (argv[i + 1] if i + 1 < len(argv) else ""))
            skip, into = not t[1], True
        elif name == "touch" and word in ("-r", "-t", "-d"):
            skip = True
        elif name == "sed" and re.fullmatch(r"-[A-Za-z]*[ef]|--expression|--file", word):
            script, skip = False, True
        elif not word.startswith("-"):
            args.append(word)
        elif name == "sed" and word.startswith(("-e", "-f", "--expression=", "--file=")):
            script = False
    if name == "dd":
        return [p for p in out + [a[3:] for a in args if a.startswith("of=")] if p]
    if name in WRITERS and (name != "sed" or any(re.match(r"-[A-Za-z]*i|--in-place", a) for a in argv[1:])):
        args = [a for a in args if a]  # sed -i '' of macOS
        if name == "chmod":  # the mode is not a path; `-w` is a mode too
            args = [a for a in args if not re.fullmatch(r"[0-7]{3,4}|[ugoa]*[-+=][-+=ugoarwxXst,]*", a)]
        out += (args if name == "mv" else []) if into else args[-1:] if name in LAST_ONLY else args[1:] if script else args
    return [p for p in out if p]


require_python()
