"""Is the dispatcher, installed as a plugin, switched on. A workshop that is a repository of its own is always on.

Off: no new agents, no merges, the hooks of the dispatcher's chat are silent and its watcher leaves within a second. Agents that
work now finish their turn; nothing is deleted, `dispatch on` goes on from the same place.

`claude plugin disable` stops the hooks only in new chats and after /reload-plugins, so there is a mark of our own,
`<state>/off`: it works at once, in Claude Code and in Codex. The watcher also leaves when it sees the plugin disabled there.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import workshop

PLUGIN = workshop.BASE
MARK = "off"
HOW = f"{PLUGIN} is switched off. Switch it on: `dispatch on`"


class Off(Exception):
    """Switched off; the text says how to switch on."""


def require_on(state: Path) -> None:
    if off(state):
        raise Off(HOW)


def config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def in_claude() -> bool:
    """The plugin is enabled in the person's own settings of Claude Code."""
    try:
        listed = json.loads((config_dir() / "settings.json").read_text(encoding="utf-8")).get("enabledPlugins") or {}
        return any(name.split("@")[0] == PLUGIN and on is not False for name, on in listed.items())
    except (OSError, ValueError, AttributeError):
        return False


def off(state: Path) -> bool:
    return (Path(state) / MARK).exists()


def by_prompt(prompt: str, state: Path) -> str | None:
    """The person's own command in a chat switches at once, by the hook: no model and no permission prompt in between."""
    asked = re.match(rf"\[?[/$]{PLUGIN}:(on|off)\b", str(prompt or "").strip())
    if not asked:
        return None
    tool = state / "core/tools/dispatch/dispatch"
    if tool.is_file():
        done = subprocess.run([str(tool), asked[1]], capture_output=True, text=True, timeout=50)
        said = (done.stdout + done.stderr).strip()
    else:
        state.mkdir(parents=True, exist_ok=True, mode=0o700)
        (state / MARK).write_text("before the first use\n", encoding="utf-8") if asked[1] == "off" else (state / MARK).unlink(missing_ok=True)
        said = f"{PLUGIN} is {asked[1]}; it has not been used on this machine yet."
    return f"Already done by the hook, run nothing. Tell the person in their language what it printed:\n{said}"


def command(sh, paths, on: bool) -> list[str]:
    import dispatch_core as core
    import engine
    if not engine.info(paths.hub):
        raise core.DispatchError("this workshop is a repository of its own, not the plugin: there is nothing to switch. An ordinary chat is not affected by it")
    if os.environ.get("UML_ROLE"):
        raise core.DispatchError("a launched agent does not switch the dispatcher: the person or the dispatcher's chat does")
    paths.ensure()
    mark = paths.state / MARK
    if on:
        mark.unlink(missing_ok=True)
        return [f"{PLUGIN} is on. The dispatcher, projects and agents are as they were; the chat of the dispatcher wakes up again after its next reply."]
    mark.write_text(f"since {core.now_iso()}\n", encoding="utf-8")
    try:
        alive = core.snapshot(sh)["terminals"]
    except core.DispatchError:
        alive = {}
    working = [r for r in core.load_runs(paths) if r.get("terminal") in alive]
    return [f"{PLUGIN} is off: chats work as if it were not installed. Nothing is deleted.",
            *([f"Agents still open: {', '.join(r['run_id'] for r in working)}. They finish what they are doing and keep their guards, but cannot merge. "
               "To close one now: `dispatch stop <run>`"] if working else []),
            f"Switch on: {paths.hub}/tools/dispatch/dispatch on"]
