#!/usr/bin/env python3
"""PreToolUse(Write|Edit|MultiEdit|NotebookEdit) hook — a launched agent writes only in its area.

Why: parallel workers were kept apart by prose only. The area is ``UML_SCOPE``
(paths from the root of the agent's copy ``UML_HUB``, comma separated; set by ``dispatch start --scope``,
by default the project folder and ``sparse_extra``); the run's record is newer: ``dispatch scope`` widens it there. Always allowed: ``work/problems/``, ``Recordings/``
(ignored by git; for a project of another repository — ``work/problems/`` of that repository, UML_REPO), the status file, plans and validation in ``$UML_STATE``, temp folders.
A researcher (UML_ROLE=research) has no area: only its report and status (and temp folders). No UML_ROLE or no UML_SCOPE → silent.
Closed to every agent: runs, consents and settings in ``$UML_STATE``; validation/ is written by a subagent only. Files written by Bash are caught by ``dispatch merge``.
"""
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402

sys.path.insert(0, str(hooklib.HUB / "tools" / "dispatch"))
from cards import ALWAYS_WRITABLE, in_scope, is_new, split_scope  # noqa: E402

TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")


def inside(path: Path, folder) -> bool:
    folder = Path(os.path.realpath(folder))
    return path == folder or folder in path.parents


def decide(data: dict) -> str | None:
    env = os.environ
    run = (hooklib.read_json(hooklib.state_dir(env) / "runs" / f"{env.get('UML_RUN')}.json") if env.get("UML_RUN") else None) or {}
    given = run.get("scope_paths") if isinstance(run, dict) else None  # the dispatcher may have widened it since the start; agents do not write this file
    scope = given if isinstance(given, list) and given else split_scope(env.get("UML_SCOPE", ""))
    research = env.get("UML_ROLE") == "research"
    if env.get("UML_ROLE") not in hooklib.AGENT_ROLES or data.get("tool_name") not in TOOLS:
        return None
    path = hooklib.edit_path(data)
    if path and (part := hooklib.protected(path, data)):
        return hooklib.not_yours(part)
    if path is None or not env.get("UML_HUB") or not (scope or research or env.get("UML_PLAIN")):
        return None
    if env.get("UML_PLAIN") and not research and inside(path, env["UML_PLAIN"]):
        return None  # a project that is an ordinary folder (tools/dispatch/plain.py)
    hub = Path(os.path.realpath(env["UML_HUB"]))
    if hub in path.parents:
        rel = path.relative_to(hub).as_posix()
        mount = hooklib.repo_mount(env)
        always = () if env.get("UML_BRANCH") or env.get("UML_PLAIN") else [f"{mount}/{p}" for p in ALWAYS_WRITABLE] if mount else ALWAYS_WRITABLE
        if not research and (rel.startswith("Recordings/") or in_scope(rel, scope, always) or is_new(rel, run.get("new_in")) and rel.count("/") > run["new_in"]["in"].count("/") + 1):
            return None
    else:
        rel = str(path)
        state = hooklib.state_dir(env)
        free = [tempfile.gettempdir(), "/tmp"] if research else [state / "plans", state / "validation", *([state / "problems"] if env.get("UML_BRANCH") or env.get("UML_PLAIN") else []), tempfile.gettempdir(), "/tmp"]
        if env.get("UML_RUN") and not research:
            free.append(state / "work" / env["UML_RUN"])  # goes with the copy (tools/dispatch/leftovers.py)
        if env.get("UML_STATUS"):
            free.append(env["UML_STATUS"])
        free += [env["UML_REPORT"]] if env.get("UML_REPORT") else []
        if any(inside(path, f) for f in free):
            return None
    if research:
        return f"{rel}: a researcher may write only the report {env.get('UML_REPORT')} and the status; describe the change in the report"
    return (f"{rel} is outside your write scope ({', '.join(scope) or env.get('UML_PLAIN')}). Do not edit it: write in the report \"needed from others\"; "
            "a lead who needs it for the task — needs_owner with a line `for: dispatcher`: the dispatcher opens the folder without a restart")


if __name__ == "__main__":
    sys.exit(hooklib.run_hook("scope-guard", decide))
