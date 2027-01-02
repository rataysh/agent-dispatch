"""The one place for heavy work on this computer, and waiting for it: a render, a Unity build, a browser with a 3D game, bots that play, neural upscaling.

The place belongs to a live process, not to a file: `heavy/holder.json` names the process and when it was born. The process is gone, or its number has gone to
another one — the place is free, nobody has to clean up. Who came first starts first. The commands are in machine.py.
"""
from __future__ import annotations

import contextlib
import fcntl
import os
from pathlib import Path
import subprocess
import time

import heat
import machine_rules

LATER = 75
TICK = 15  # seconds between two tries
SILENT = 90  # a waiter that has not tried for so long does not hold the others up


def ps(*args: str) -> str:
    try:
        return subprocess.run(["ps", *args], capture_output=True, text=True, errors="replace", timeout=5, env={**os.environ, "LC_ALL": "C", "TZ": "UTC"}).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def born(pid: int) -> str:
    return " ".join(ps("-o", "lstart=", "-p", str(pid)).split())


def alive(pid, since: str = "") -> bool:
    """That very process: a number is given again after a restart."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except PermissionError:
        pass
    except (OSError, OverflowError):
        return False
    return not since or (found := born(pid)) == since or not found


def family(pid: int) -> set[int]:
    """The process and those that started it."""
    parents = {int(a): int(b) for a, b, *_ in (row.split() for row in ps("-Axo", "pid=,ppid=").splitlines() if len(row.split()) == 2)}
    out = set()
    while pid > 1 and pid not in out:
        out.add(pid)
        pid = parents.get(pid, 0)
    return out


def left_behind(state: Path, group) -> bool:
    """The script was killed, and the Blender it had started still works: the same process group, a heavy program by its name."""
    if not isinstance(group, int) or group <= 1:
        return False
    names = [x.lower() for x in machine_rules.load(state)["heavy_programs"]]
    rows = (row.split(None, 1) for row in ps("-Axo", "pgid=,comm=").splitlines())
    return any(len(r) == 2 and r[0] == str(group) and os.path.basename(r[1].strip()).lower() in names for r in rows)


def group_of(pid: int) -> int:
    try:
        return os.getpgid(pid)
    except OSError:
        return 0


def holder(state: Path) -> dict | None:
    it = heat.read(state / "heavy/holder.json")
    if not alive(it.get("pid"), it.get("born") if isinstance(it.get("born"), str) else "") and not left_behind(state, it.get("group")):
        return None
    return {"pid": it["pid"], "what": str(it.get("what") or "heavy work"), "run": str(it.get("run") or ""), "since": heat.number(it.get("since"))}


def place_in_line(w: dict, passed: bool) -> tuple:
    """Who came first goes first; short work goes before the long, unless the one before it has done so already: the long do not wait for ever."""
    return (not w["short"] or passed, w["since"], w["pid"])


def waiting(state: Path) -> list[dict]:
    """Who waits now, the first first; one whose process is gone does not."""
    out = []
    for path in (state / "heavy/waits").glob("*.json"):
        it = heat.read(path)
        if not path.stem.isdigit() or not alive(int(path.stem), it.get("born") if isinstance(it.get("born"), str) else ""):
            with contextlib.suppress(OSError):
                path.unlink()
        elif all(isinstance(it.get(k), str) for k in ("what", "run", "why")):
            out.append({"pid": int(path.stem), **{k: it[k] for k in ("what", "run", "why")}, **{k: heat.number(it.get(k)) for k in ("since", "until", "seen")}, "short": it.get("short") is True})
    return sorted(out, key=lambda w: (w["since"], w["pid"]))


def claim(state: Path, what: str, run: str, pid: int, now: float, passing: bool = False) -> bool:
    """`passing` — ahead of a long one that came earlier."""
    try:
        (state / "heavy").mkdir(mode=0o700, parents=True, exist_ok=True)
        with open(state / "heavy/lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if holder(state):
                return False
            heat.write(state / "heavy/holder.json", {"pid": pid, "born": born(pid), "group": group_of(pid), "what": what, "run": run, "since": now})
            heat.write(state / "heavy/passed.json", {"passed": passing})
    except OSError:  # no place to write it down: work is not held up for that
        pass
    return True


def release(state: Path, pid: int) -> None:
    with contextlib.suppress(OSError):
        with open(state / "heavy/lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if (held := holder(state)) and held["pid"] == pid:
                (state / "heavy/holder.json").unlink()


class Waiter:
    """One line of the list, kept fresh while its process waits."""

    def __init__(self, state: Path, what: str, run: str, now: float, short: bool = False):
        self.path, self.data = state / "heavy/waits" / f"{os.getpid()}.json", {"what": what, "run": run, "since": now, "born": born(os.getpid()), "short": short}
        with contextlib.suppress(OSError):
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)

    def tell(self, why: str, until: float, now: float) -> None:
        with contextlib.suppress(OSError):
            heat.write(self.path, {**self.data, "why": why, "until": until, "seen": now})

    def gone(self) -> None:
        with contextlib.suppress(OSError):
            self.path.unlink()


def take(state: Path, what: str, run: str, pid: int, ask=None, clock=time.time, sleep=time.sleep, say=print, short: bool = False) -> int:
    """0 — the place is pid's, start; LATER — not started. A script inside heavy work that has the place already passes at once. `short` — a couple of minutes: it goes before the long ones that wait.

    Two clocks: while another job holds the place, `turn_minutes`; once only the Mac itself is in the way, `wait_minutes`."""
    import machine
    ask = ask or (lambda waited, now: machine.ask(state, "heavy", waited, now))
    if (held := holder(state)) and held["pid"] in family(pid):
        return 0
    rules, start, alone, told = machine_rules.load(state), clock(), None, None
    longest, turn = rules["wait_minutes"] * 60, rules["turn_minutes"] * 60
    me, whose, mine = Waiter(state, what, run, start, short), born(pid), {"short": short, "since": start, "pid": os.getpid()}
    try:
        while True:
            if not alive(pid, whose):
                return LATER  # the script that asked is gone
            now, held = clock(), holder(state)
            passed = heat.read(state / "heavy/passed.json").get("passed") is True
            others = [w for w in waiting(state) if w["pid"] != os.getpid() and w["why"] != "pause" and now - w["seen"] < SILENT]
            first = min((w for w in others if place_in_line(w, passed) < place_in_line(mine, passed)), key=lambda w: place_in_line(w, passed), default=None)
            if other := held or first:
                alone, why, until, words = None, "turn", start + turn, f"{'heavy work runs already' if held else 'somebody is before it'}: {other['what']}"
            else:
                alone = now if alone is None else alone
                answer = ask(now - alone, now)
                if answer.go and claim(state, what, run, pid, now, short and any(not w["short"] and w["since"] < start for w in others)):
                    if told or answer.notes:
                        say(f"{what}: {answer.line()}")
                    return 0
                why, until, words = (answer.why or [("turn", "")])[0][0], alone + longest, answer.line()
            if now >= until:
                say(f"{what} is not started after {(now - start) / 60:.0f} min: {words}. Do other work and repeat the same command later.")
                return LATER
            me.tell(why, until, now)
            if told != why:
                say(f"{what} waits, {words}. It starts by itself, or gives up at {time.strftime('%H:%M', time.localtime(until))}.")
                told = why
            sleep(TICK)
    finally:
        me.gone()


def pause(state: Path, what: str, run: str, check: bool = False, ask=None, clock=time.time, sleep=time.sleep, say=print) -> int:
    """0 — the next frame may be drawn. The place stays with the render."""
    import machine
    ask = ask or (lambda waited, now: machine.ask(state, "render", waited, now))
    start, parent = clock(), os.getppid()
    if ask(0, start).go:
        return 0
    if check:
        return LATER
    longest, me = machine_rules.load(state)["wait_minutes"] * 60, Waiter(state, what, run, start)
    say(f"{what} is paused between frames until the Mac has cooled down.")
    try:
        while not (answer := ask((now := clock()) - start, now)).go:
            if os.getppid() != parent:
                return LATER  # the render that asked is gone
            me.tell("pause", max(start + longest, now), now)
            sleep(TICK)
        say(f"{what} goes on after {(now - start) / 60:.0f} min: {answer.line()}.")
        return 0
    finally:
        me.gone()
