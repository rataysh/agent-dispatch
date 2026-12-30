"""Is the dispatcher, installed as a plugin, switched on. A workshop that is a repository of its own is always on.

Off: no new agents, no messages and answers to them, no merges (WHILE_OFF — what still works), the hooks of the dispatcher's chat are silent and its watcher leaves within a second. Agents that
work now finish their turn; nothing is deleted, `dispatch on` goes on from the same place.

`claude plugin disable` stops the hooks only in new chats and after /reload-plugins, so there is a mark of our own,
`<state>/off`: it works at once, in Claude Code and in Codex. The watcher also leaves when it sees the plugin disabled there.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import workshop

PLUGIN = workshop.BASE
MARK = "off"
LOCK = "switch.lock"  # held while an agent is started or gets a message
WAIT = 40.0  # the plugin's hook gives `off` 50 seconds
# Looking, closing and taking back; all other commands start something, tell an agent something or record a consent. undo and watch look at the switch themselves
WHILE_OFF = ("status", "inbox", "close", "attach", "screen", "file", "stop", "clean", "reject", "show-first", "backlog", "recover", "undo", "tokens", "queue", "machines", "watch", "on", "off")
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
    code, said = turn(state, asked[1])
    done = "Already done by the hook" if code == 0 else "The hook could not do it"
    return f"{done}, run nothing. Tell the person in their language what it printed:\n{said}"


def turn(state: Path, to: str) -> tuple[int, str]:
    """(exit code, what to say). The tool does it; before the first use there is none, and the mark is put here. Nothing is run, written or closed
    in a state folder that is somebody else's or open to others behind a link."""
    try:
        if to == "off" or os.path.lexists(state):
            workshop.private(state)
        tool = state / "core/tools/dispatch/dispatch"
        if tool.is_file():
            done = subprocess.run([str(tool), to], capture_output=True, text=True, timeout=50)
            return done.returncode, (done.stdout + done.stderr).strip()
        if to == "on":
            (state / MARK).unlink(missing_ok=True)
        else:
            with open(os.open(state / MARK, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600), "w", encoding="utf-8") as f:
                f.write("before the first use\n")
    except (OSError, workshop.Broken, subprocess.TimeoutExpired) as e:
        return 1, f"{PLUGIN} is not switched {to}: {e}"
    return 0, f"{PLUGIN} is {to}; it has not been used on this machine yet."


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
    began = time.monotonic()
    mark.write_text(f"since {core.now_iso()}\n", encoding="utf-8")
    import assist
    import autostart
    autostart.remove(paths, running=lambda: assist.running(paths.state))  # the process of a helper: until `on` it does not start by itself
    late = []
    try:
        with core.file_lock(paths.state / "locks" / LOCK, wait=max(5.0, WAIT - (time.monotonic() - began))):
            pass  # what had begun before the mark is finished: it is among the open agents below
    except core.Busy:
        late = ["One start or message had begun before this and is not finished yet: look at `dispatch status` in a minute."]
    try:
        alive = core.snapshot(sh)["terminals"]
    except core.DispatchError:
        alive = {}
    working = [r for r in core.load_runs(paths) if r.get("terminal") in alive]
    return [f"{PLUGIN} is off: chats work as if it were not installed. Nothing is deleted.",
            *([f"Agents still open: {', '.join(r['run_id'] for r in working)}. They finish what they are doing and keep their guards, but cannot merge, and nothing is sent to them. "
               "To close one now: `dispatch stop <run>`"] if working else []), *late,
            f"Switch on: {paths.hub}/tools/dispatch/dispatch on"]


if __name__ == "__main__":  # hook.sh switch on|off <state>: a chat whose hooks are not approved
    if len(sys.argv) != 3 or sys.argv[1] not in ("on", "off"):
        sys.exit(2)
    result, text = turn(Path(sys.argv[2]), sys.argv[1])
    print(text, file=sys.stderr if result else sys.stdout)
    sys.exit(result)
