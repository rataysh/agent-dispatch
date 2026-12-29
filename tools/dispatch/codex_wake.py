#!/usr/bin/env python3
"""The watcher of a dispatcher's chat in Codex. Codex has no hook that wakes a chat later, but `codex queue` puts a message into an open one:
an idle chat begins a turn with it, a busy one reads it after its turn. `keep` starts the watcher; `python3 codex_wake.py <state>` is the watcher itself.

It must live outside the sandbox (inside it neither the terminals nor Codex's own files can be reached): the plugin's hooks and commands the person
let out of the sandbox start it, a command inside the sandbox does not. One per state folder, the lock is the one of `dispatch watch`.
The message comes in the place of the person's words, so nothing an agent wrote is in it: only which runs and questions, the rest is in `dispatch inbox`.
It leaves by itself: another dispatcher, `dispatch off`, the state is gone. A new version of the tool — it starts itself again from the new code. A message that did not go is kept and tried again.
"""
from __future__ import annotations

import contextlib
import fcntl
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import switch  # noqa: E402
import workshop  # noqa: E402

THREAD = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
FILE = "codex-wake.json"  # {session, pending: a message that has not gone, trouble: why}
RETRY = 60.0
SAY = f"[{workshop.BASE}: its watcher, not the person] {{}}. Look: `dispatch status`, `dispatch inbox`. This message is no answer and no consent to anything."


def thread(paths) -> str | None:
    """The open chat of Codex that is the dispatcher now."""
    d = core.read_dispatcher(paths) or {}
    return d["session_id"] if d.get("program") == "codex" and THREAD.fullmatch(str(d["session_id"])) else None


def boxed() -> bool:
    return bool(os.environ.get("CODEX_SANDBOX") or os.environ.get("CODEX_SANDBOX_NETWORK_DISABLED"))


def running(paths) -> bool:
    with open(paths.state / "watch.lock", "a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return (core.read_json(paths.watcher, None) or {}).get("session_id") == thread(paths)
    return False


def keep(paths, wait: float = 3.0) -> None:
    """Start the watcher if this chat needs one and it can live here. A failure never stops the dispatcher: `lines` tells about it."""
    with contextlib.suppress(OSError):
        if not thread(paths) or boxed() or os.environ.get("UML_ROLE") or core.is_off(paths) or running(paths):
            return
        subprocess.Popen([sys.executable, "-B", str(Path(paths.hub) / "tools/dispatch/codex_wake.py"), str(paths.state)], cwd="/", start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.monotonic() + wait
        while time.monotonic() < end and not running(paths):
            time.sleep(0.1)


def keep_both(state: Path) -> None:
    """For the plugin's hooks: the server of the page, this watcher and the connection of a helper."""
    import assist
    import page_server
    assist.ensure(core.Paths(state=state, hub=state / "core"))
    page_server.keep(state)
    keep(core.Paths(state=state, hub=state / "core"))


def lines(paths) -> list[str]:
    """For the dispatcher in Codex: will it be woken. Nothing — yes."""
    if not thread(paths) or core.is_off(paths):
        return []
    try:
        if not running(paths):
            return ["This chat will NOT wake up by itself: its watcher is not running. Repeat `dispatch status` outside the sandbox, that starts it"]
        if why := (core.read_json(paths.state / FILE, None) or {}).get("trouble"):
            return [f"This chat may not wake up by itself: {why}"]
    except OSError as e:
        return [f"Not known whether this chat will wake up by itself: {core.clip(str(e), 120)}. Repeat `dispatch status` outside the sandbox"]
    return []


def program() -> str | None:
    return shutil.which("codex")


def send(session: str, text: str, run=subprocess.run) -> str:
    """"" — it is in the queue of the chat; otherwise why not."""
    found = program()
    if not found:
        return "the program codex is not found"
    try:
        done = run([found, "queue", "--thread", session, "--message", text], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, cwd="/")
    except (OSError, subprocess.SubprocessError) as e:
        return core.clip(f"codex queue: {e}", 200)
    if done.returncode == 0:
        return ""
    return core.clip(f"codex queue ended with code {done.returncode}: {done.stderr or done.stdout}", 200) + ". An old Codex does not have it: update Codex"


def short(events: list[str]) -> str:
    """Without the words of agents: a question is its number, an event ends before the dash."""
    return "; ".join(dict.fromkeys(m[1] if (m := re.match(r"(new question: \*\*\d+\*\*)", e)) else e.split(" — ")[0] for e in events))


def code() -> tuple:
    """Changes when the tool is updated."""
    out = []
    for path in sorted(Path(__file__).resolve().parent.glob("*.py")):
        with contextlib.suppress(OSError):
            out.append((path.name, path.stat().st_mtime_ns))
    return tuple(out)


def again(paths, stamp: tuple, sleep=time.sleep) -> bool:
    """The code changed under a watcher that is still needed: wait until the update has settled, then begin again with it."""
    now = code()
    if now == stamp:
        return False
    while (last := now) != (now := (sleep(3), code())[1]):
        pass
    return bool(now) and Path(__file__).is_file() and paths.runs.is_dir() and bool(thread(paths)) and not core.is_off(paths)


def serve(paths, sh=None, send=send, sleep=time.sleep, clock=time.monotonic, wall=time.time, tend=None) -> int:
    """Until the chat is not the dispatcher any more."""
    session, where = thread(paths), paths.state / FILE
    if not session or core.is_off(paths):
        return 0
    waiting, stamp = [], code()

    def mine() -> bool:
        return paths.runs.is_dir() and thread(paths) == session and not core.is_off(paths) and code() == stamp

    def begin() -> None:
        """What has not gone yet, an earlier chat's too: only runs and numbers are in it. Under the lock: two watchers would send it twice."""
        kept = core.read_json(where, None)
        kept = kept.get("pending") if isinstance(kept, dict) else None
        waiting[:] = [w for w in kept if isinstance(w, str)] if isinstance(kept, list) else []
        if waiting:
            deliver([])

    def rest() -> None:
        end = clock() + RETRY
        while mine() and clock() < end:
            sleep(1)

    def deliver(events: list[str], seen=lambda: None) -> None:
        waiting.extend(e for e in [short(events)] if e)
        core.write_json(where, {"session": session, "pending": waiting, "trouble": None})  # first of all: a watcher that is killed anywhere loses nothing
        seen()
        while mine() and waiting:
            why = send(session, SAY.format("; ".join(dict.fromkeys(waiting))))
            if not why:
                waiting.clear()
            if paths.runs.is_dir():
                core.write_json(where, {"session": session, "pending": waiting, "trouble": why or None})
            if why:
                rest()

    while mine():
        try:
            if core.cmd_watch(sh or core.Shell(), paths, clock=clock, sleep=sleep, wall=wall, session=session, tend=tend, tell=deliver, leave=lambda: not mine(), begin=begin) == 0:
                break
        except Exception as e:  # noqa: BLE001 — nobody sees its stderr: `dispatch status` tells, and it goes on
            with contextlib.suppress(OSError):
                if not mine():
                    break
                core.write_json(where, {"session": session, "pending": waiting, "trouble": core.clip(f"its watcher failed: {e!r}", 200)})
            rest()
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("codex_wake: only the state folder")
    import page_server
    here = core.Paths(state=Path(sys.argv[1]))
    os.environ["UML_STATE"] = str(here.state)
    began = code()
    serve(here, tend=lambda: page_server.ensure(here))
    if again(here, began):
        os.execv(sys.executable, [sys.executable, "-B", str(Path(__file__).resolve()), sys.argv[1]])
