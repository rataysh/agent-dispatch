#!/usr/bin/env python3
"""How hot the Mac is: the level the system gives, the stage the rules go by, a journal of changes. What may start at which stage — machine.py.

    python3 tools/dispatch/heat.py          # the journal

The level is the system's own (OSThermalNotification.h; NSProcessInfo.thermalState names them nominal, fair, serious, critical). It is read inside this
process: no rights, no other program, under a millisecond. The watcher, the page's server and everybody who waits look every 15-20 seconds (look); `ps` runs only
when the level changes. The stage follows the level, but hot counts only after two minutes in a row, and the way back is a whole minute of normal: the level goes to and fro at the edge.

`<state>/heat/`: now.json — the level, the stage and since when, when last seen; journal.jsonl — a line for each change.
"""
from __future__ import annotations

import contextlib
import ctypes
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import machine_rules

NORMAL, WARM, HOT, CRITICAL = range(4)
NAMES = ("normal", "warm", "hot", "critical", "critical")
KEY = b"com.apple.system.thermalpressurelevel"
MAC = sys.platform == "darwin"
EVERY = 20  # seconds between two looks of a process that lives long
GAP = 300  # nobody has looked for so long: what was before says nothing about now, and the journal says so
BUSY = 50  # per cent of a core: a program worth a word in the journal


def level() -> int | None:
    if said := os.environ.get("UML_HEAT_LEVEL"):  # tests
        return int(said) if said.isdigit() else None
    if not MAC:
        return None
    try:
        lib, token, value = ctypes.CDLL(None), ctypes.c_int(), ctypes.c_uint64()
        if lib.notify_register_check(KEY, ctypes.byref(token)):
            return None
        failed = lib.notify_get_state(token, ctypes.byref(value))
        lib.notify_cancel(token)
        return None if failed or value.value >= len(NAMES) else value.value
    except (OSError, AttributeError):
        return None


def read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write(path: Path, data: dict) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def number(value) -> float:
    return value if isinstance(value, (int, float)) and abs(value) < 1e11 else 0  # a time of a far future or NaN in a broken file


# ---------------------------------------------------------------- the journal


def ps(*args: str) -> str:
    try:
        return subprocess.run(["ps", *args], capture_output=True, text=True, errors="replace", timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def work(state: Path, ps=ps) -> list[str]:
    """The heavy programs of this moment, the known ones with the task they belong to. Only names: the words of a command may be private."""
    known, busy, heavy = [], [], [x.lower() for x in machine_rules.load(state)["heavy_programs"]]
    for row in ps("-Axo", "pid=,pcpu=,comm=").splitlines():
        parts = row.split(None, 2)
        if len(parts) < 3:
            continue
        name = parts[2].rsplit("/", 1)[-1]
        with contextlib.suppress(ValueError):
            if name.lower() in heavy:
                line = ps("-ww", "-o", "command=", "-p", parts[0])
                run = next((p.stem for p in (state / "runs").glob("*.json") if re.search(rf"(?<![\w-]){re.escape(p.stem)}(?![\w-])", line)), "")
                known.append(f"{name} ({run})" if run else name)
            elif float(parts[1].replace(",", ".")) >= BUSY:
                busy.append((float(parts[1].replace(",", ".")), name))
    return list(dict.fromkeys(known + [name for _, name in sorted(busy, reverse=True)[:5]]))


def advance(was: dict, found: int | None, now: float, rules: dict) -> dict:
    """The record after one more look. `stage` is what the rules go by."""
    fresh = 0 <= now - number(was.get("seen")) <= GAP
    before = was if fresh else {}
    new = {"level": found, "since": number(was.get("since")) if was and was.get("level") == found else now, "seen": now, "stage": NORMAL}
    if before.get("level", 0) is None:  # one look without an answer does not cool the Mac down
        earlier = before.get("before") if isinstance(before.get("before"), dict) else {}
        before = earlier if now - number(earlier.get("seen")) <= GAP else {}
    if found is None:
        return {**new, "before": before} if before else new
    if found >= HOT:
        new["hot_since"] = number(before.get("hot_since")) or now
    if found == NORMAL:
        new["calm_since"] = number(before.get("calm_since")) or now
        if now - new["calm_since"] >= rules["calm_seconds"]:
            return new
    reached = CRITICAL if found >= CRITICAL else HOT if found == HOT and now - new["hot_since"] >= rules["hot_after_seconds"] else min(found, WARM)
    held = min(int(number(before.get("stage"))), HOT)  # critical is over as soon as the level says so, hot is not
    return {**new, "stage": max(reached, held)}


def look(state: Path, now: float | None = None, level=level, work=work) -> int | None:
    """One look: a change of the level becomes a line of the journal. Never an error: those who call it have other work."""
    found, now = level(), time.time() if now is None else now
    if not state.is_dir() or found is None and not MAC:
        return found
    with contextlib.suppress(OSError):
        folder = state / "heat"
        folder.mkdir(mode=0o700, exist_ok=True)
        with open(folder / "lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)  # somebody else looks right now: enough
            was = read(folder / "now.json")
            gap, changed = bool(was) and now - number(was.get("seen")) > GAP, not was or was.get("level") != found
            new = advance(was, found, now, machine_rules.load(state))
            if not changed and not gap and new["stage"] == was.get("stage") and 0 <= now - number(was.get("seen")) < 60:
                return found
            if changed or gap:
                row = {"at": stamp(now), "level": found, "name": "no answer" if found is None else NAMES[found], "work": work(state) if changed and was or found else [],
                       **({"not_watched_since": stamp(number(was.get("seen")))} if gap else {})}
                with open(folder / "journal.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
            write(folder / "now.json", new)
    return found


def stage(state: Path, found: int | None, now: float) -> int:
    """The stage at this moment, whoever wrote the last record."""
    return advance(read(state / "heat/now.json"), found, now, machine_rules.load(state))["stage"]


def said(state: Path, now: float) -> dict:
    """The last record; {} — nobody has looked lately."""
    it = read(state / "heat/now.json")
    if not it or now - number(it.get("seen")) > GAP:
        return {}
    level = it.get("level")
    return {"level": int(level) if isinstance(level, (int, float)) and 0 <= level < len(NAMES) else None, "stage": min(max(int(number(it.get("stage"))), NORMAL), CRITICAL), "since": number(it.get("since"))}


def stamp(at: float) -> str:
    return dt.datetime.fromtimestamp(at).isoformat(sep=" ", timespec="seconds")


def journal(state: Path) -> list[str]:
    try:
        rows = (state / "heat/journal.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return ["The journal is empty: nobody has looked yet."]
    out = []
    for row in rows:
        with contextlib.suppress(ValueError, KeyError, TypeError):
            it = json.loads(row)
            out.append(f"{it['at']} · {it['name']}" + (f" · nobody looked since {it['not_watched_since']}" if it.get("not_watched_since") else "") + (f" · {', '.join(it['work'])}" if it.get("work") else ""))
    return out


if __name__ == "__main__":
    import workshop
    print("\n".join(journal(workshop.state_dir())))
