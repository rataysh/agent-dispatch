#!/usr/bin/env python3
"""Starts that wait: `dispatch start` on a busy or hot computer puts the start here, and it begins by itself when machine.py allows. `dispatch queue` shows them, `--drop N` takes one away.

Everything about the start is checked before it is put here; the task is copied, so its file may go. `<state>/queue/<n>.json` — one start; a small process of its own
(this file) tries every 15 seconds, one start at a time, and leaves when nothing is left. It died — the watcher and the next `dispatch queue` start it again.
A start that failed stays in the list with its reason, and the dispatcher is woken: it is not repeated by itself.
"""
from __future__ import annotations

import contextlib
import fcntl
import os
from pathlib import Path
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import heat  # noqa: E402
import machine  # noqa: E402
import machines  # noqa: E402
import machine_rules  # noqa: E402

TICK = 15
TOOL = Path(__file__).resolve().parent / "dispatch"
KEYS = {"state": str, "project": str, "title": str, "task": str, "why": str, "cwd": str, "tool": str, "at": (int, float), "argv": list, "env": dict}
CHAT = "CLAUDE_CODE_SESSION_ID"  # who may start was settled when it was put here; by then another chat may be the dispatcher


def folder(paths) -> Path:
    return paths.state / "queue"


def items(paths) -> list[dict]:
    found = [core.read_json(p, None) for p in folder(paths).glob("*.json")]
    return sorted((it for it in found if isinstance(it, dict) and isinstance(it.get("n"), int) and all(isinstance(it.get(k), t) for k, t in KEYS.items())), key=lambda it: it["n"])


def waits(paths) -> list[dict]:
    return [it for it in items(paths) if it.get("state") == "waits"]


def lock(paths):
    return core.file_lock(folder(paths) / "change.lock", wait=10)


def save(paths, it: dict) -> None:
    core.write_json(folder(paths) / f"{it['n']}.json", it)


def put(paths, argv: list[str], task: str, why: str, project: str, title: str, role: str, matters: list[str], now: float | None = None) -> dict:
    """The same start twice is one: a dispatcher that has forgotten asks again."""
    folder(paths).mkdir(mode=0o700, parents=True, exist_ok=True)
    with lock(paths):
        have = items(paths)
        same = next((it for it in have if it["state"] != "failed" and (it["project"], it["title"], it["task"]) == (project, title, task)), None)
        if same:
            if same["state"] == "waits" and same["argv"] != argv:  # another model or scope: the last word counts
                save(paths, same := {**same, "argv": argv})
            return {**same, "again": True}
        it = {"n": max([it["n"] for it in have] + [int(heat.number(core.read_json(folder(paths) / "last", 0)))]) + 1, "state": "waits", "project": project, "title": title, "role": role, "matters": matters, "argv": argv, "task": task,
              "why": why, "at": time.time() if now is None else now, "cwd": os.getcwd(), "tool": str(TOOL), "env": {k: v for k, v in os.environ.items() if k.startswith("UML_")}}
        core.write_json(folder(paths) / "last", it["n"])
        save(paths, it)
    return it


def drop(paths, n: int) -> str:
    with lock(paths):
        it = next((it for it in items(paths) if it["n"] == n), None)
        if not it:
            raise core.DispatchError(f"no start {n} in the queue: `dispatch queue`")
        if os.environ.get("UML_ROLE") and it["env"].get("UML_RUN") != os.environ.get("UML_RUN"):
            raise core.DispatchError(f"start {n} is not yours: the dispatcher takes it away")
        if it["state"] == "starting" and running(paths):
            raise core.DispatchError(f"start {n} begins right now: look at `dispatch status` in a minute, then `dispatch stop <run>`")
        (folder(paths) / f"{n}.json").unlink(missing_ok=True)
    return f"start {n} is taken away: {it['project']} · {it['title']}"


def lines(paths) -> list[str]:
    out = []
    for it in items(paths):
        since = time.strftime("%H:%M", time.localtime(it["at"]))
        how = {"waits": f"waits since {since}: {it['why']}", "starting": "begins now"}.get(it["state"], f"did not start: {core.clip(it.get('error'), 400)}. Start it again yourself, or")
        out.append(f"Queued start {it['n']} · {it['project']} · {it['title']} · {how}" + (f" · take away: `dispatch queue --drop {it['n']}`" if it["state"] != "starting" else ""))
    return out


# ---------------------------------------------------------------- the process that starts them


def running(paths) -> bool:
    if not folder(paths).is_dir():
        return False
    with open(folder(paths) / "lock", "a+") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def ensure(paths) -> None:
    """Something waits and nobody watches it: start the process. A failure stops nobody, the next look tries again."""
    with contextlib.suppress(OSError):
        if any(it["state"] != "failed" for it in items(paths)) and not core.is_off(paths) and not running(paths):
            env = {k: v for k, v in os.environ.items() if not k.startswith("UML_") and k != CHAT}
            subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()), str(paths.state), str(paths.hub)], cwd="/", env=env, start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run_start(paths, it: dict) -> tuple[int, str, str]:
    """The very same command with the task from the queue. (code, stdout, stderr)"""
    task, tool = folder(paths) / f"{it['n']}.md", it["tool"] if os.path.isfile(it["tool"]) else str(TOOL)  # an agent starts its helpers from its own copy of the workshop
    task.write_text(it["task"], encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("UML_") and k != CHAT}
    try:
        done = subprocess.run([sys.executable, "-B", tool, *it["argv"], "--task-file", str(task), "--queued", str(it["n"])], cwd=it["cwd"] if os.path.isdir(it["cwd"]) else "/",
                              env={**env, **it["env"], "UML_STATE": str(paths.state)}, capture_output=True, text=True, timeout=1800, stdin=subprocess.DEVNULL)
        return done.returncode, done.stdout, done.stderr
    except (OSError, subprocess.SubprocessError) as e:
        return 1, "", str(e)
    finally:
        task.unlink(missing_ok=True)


def begin(paths, n: int, start=run_start, sh=None) -> None:
    with lock(paths):
        it = next((x for x in waits(paths) if x["n"] == n), None)
        if not it:
            return  # taken away a moment ago
        it["state"] = "starting"
        save(paths, it)
    parent = it["env"].get("UML_RUN")
    if parent and (core.read_json(paths.runs / f"{parent}.json", None) or {}).get("state") not in core.ACTIVE_RUN_STATES:
        code, out, err = 1, "", f"{parent}, the agent that asked for it, is finished"
    else:
        code, out, err = start(paths, it)
    if code == machine.LATER:  # the Mac has changed its mind. No lock from here on: nobody else changes one that is starting, and what came of it must not be lost
        save(paths, {**it, "state": "waits"})
    elif code:
        save(paths, {**it, "state": "failed", "error": core.clip(err or out or f"code {code}", 1000)})
    else:
        (folder(paths) / f"{n}.json").unlink(missing_ok=True)
    if parent and code != machine.LATER:
        run = re.match(r"started (\S+)", out)
        said = f"Your queued start \"{it['title']}\" has begun: run {run[1] if run else '— see `dispatch status`'}" if not code else f"Your queued start \"{it['title']}\" failed: {core.clip(err or out, 400)}"
        with contextlib.suppress(core.DispatchError):
            core.cmd_send(sh or core.Shell(), paths, parent, said)


def waited(paths, n: int) -> float:
    """Seconds the start has stood here: the start itself asks by the same clock as the queue."""
    return next((max(0.0, time.time() - it["at"]) for it in items(paths) if it["n"] == n), 0.0)


def tried(paths, turn) -> bool:
    try:
        return turn(paths)
    except core.Busy:  # somebody holds the list: the next try
        return True


def turn(paths, ask=None, now: float | None = None, start=run_start, sh=None) -> bool:
    """One try. False — nothing waits any more."""
    left, now = waits(paths), time.time() if now is None else now
    if not left:
        return False
    it = left[0]
    if ask is None and machines.names(paths.state):  # with a helper the first one that has a computer for it, not only the first
        free = lambda x: machine.ask(paths.state, "agent", now - x["at"], now).go and (x["env"].get("UML_ROLE") or "--heavy" not in x["argv"] or machines.heavy_here(paths.state))  # noqa: E731
        if ready := next((x for x in left if machines.may_begin(paths, x, bool(free(x)))), None):
            begin(paths, ready["n"], start, sh)
            return True
    answer = (ask or (lambda waited: machine.ask(paths.state, "agent", waited, now)))(now - it["at"])
    if answer.go:
        begin(paths, it["n"], start, sh)
    elif (why := answer.line()) != it["why"]:
        with lock(paths):
            if (folder(paths) / f"{it['n']}.json").is_file():
                save(paths, {**it, "why": why})
    return True


def serve(paths, sleep=time.sleep, turn=turn) -> int:
    """Until nothing is left. One more look after the lock is given back: something may have been put in at the last moment."""
    while waits(paths) or any(it["state"] == "starting" for it in items(paths)):
        try:
            with core.file_lock(folder(paths) / "lock", wait=0):
                for it in items(paths):
                    if it["state"] == "starting":  # the process before this one died in the middle
                        save(paths, {**it, "state": "failed", "error": "the computer or the queue stopped while it was starting; whether the agent is there, `dispatch status` says"})
                while paths.runs.is_dir() and not core.is_off(paths) and TOOL.is_file() and tried(paths, turn):
                    sleep(TICK)
        except core.Busy:
            return 0
        if not paths.runs.is_dir() or core.is_off(paths) or not TOOL.is_file():
            return 0
    return 0


# ---------------------------------------------------------------- for the watcher


def events(paths, seen: dict, now: float) -> list[str]:
    """A start that failed, and one that has waited longer than the longest wait; once each."""
    told, out, have = seen.setdefault("queue", []), [], items(paths)
    told[:] = [x for x in told if any(x in (f"{it['n']} failed", f"{it['n']} late") for it in have)]
    longest = machine_rules.load(paths.state)["wait_minutes"] * 60
    for it in have:
        key = f"{it['n']} failed" if it["state"] == "failed" else f"{it['n']} late" if it["state"] == "waits" and now - it["at"] > longest + 60 else ""
        if key and key not in told:
            told.append(key)
            out.append(f"queued start {it['n']} ({it['project']} · {it['title']}) " + (f"did not start: {core.clip(it.get('error'), 300)}" if it["state"] == "failed" else f"still waits: {it['why']}. Tell the person what holds it"))
    return out


def matters(paths) -> set[str]:
    """Cards a queued start is for: they have their outcome, it only waits."""
    return {key for it in items(paths) if it["state"] != "failed" for key in it.get("matters") or []}


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("starts: only the state folder and the workshop; to look at the queue — `dispatch queue`")
    sys.exit(serve(core.Paths(state=Path(sys.argv[1]), hub=Path(sys.argv[2]))))
