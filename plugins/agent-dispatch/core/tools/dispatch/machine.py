#!/usr/bin/env python3
"""May new work start on this computer now? The one answer, by load, heat, free disk and the one heavy job: for `dispatch start` and for heavy work.

    python3 tools/dispatch/machine.py                                      # how it is now
    python3 tools/dispatch/machine.py check agent|heavy                    # one line; 0 — may start, 75 — not now
    python3 tools/dispatch/machine.py run --for "a render" -- blender …    # waits, takes the heavy place, becomes that command
    python3 tools/dispatch/machine.py take --for "a render"                # the same for a script: the place is held while the caller lives
    python3 tools/dispatch/machine.py pause --for "a render" [--check]     # between two frames: returns when the render may go on; --check — 75 at once instead
    python3 tools/dispatch/machine.py rules [--set wait_minutes=20]        # the table and the person's own numbers

The numbers are in machine.json (machine_rules.py), waiting and the heavy place in heavy.py, the sensor in heat.py. The sensor does not answer — only
load and disk count, and it is said.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import shutil
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import heat  # noqa: E402
import heavy  # noqa: E402
import machine_rules  # noqa: E402
import waking  # noqa: E402

LATER = 75  # the exit code "not now, try again later"
KINDS = ("agent", "heavy", "render")
STAGES = ("normal", "warm", "hot", "critical")


@dataclass
class Now:
    load: float  # per core, one minute
    disk: float  # GB free
    level: int | None = 0  # of the system; None — no answer
    stage: int = 0  # what the rules go by


@dataclass
class Answer:
    go: bool
    why: list = field(default_factory=list)  # [(heat|load|disk, words)] — what holds it
    notes: list = field(default_factory=list)

    def line(self) -> str:
        words = [w for _, w in self.why] + self.notes
        return ("may start" if self.go else "not now") + (": " + "; ".join(words) if words else "")


def number(name: str, real) -> float:
    try:
        return float(os.environ[name])  # tests
    except (KeyError, ValueError):
        return real()


def load() -> float:
    try:
        return waking.load(os.getloadavg()[0] / (os.cpu_count() or 1), 1.0)
    except OSError:
        return 0.0


def now_is(state: Path, at: float | None = None, level=None) -> Now:
    at, level = time.time() if at is None else at, level or heat.level
    found = heat.look(state, at, level)
    return Now(number("UML_LOAD_PER_CORE", load), number("UML_DISK_FREE_GB", lambda: shutil.disk_usage(Path(__file__).anchor if not state.is_dir() else state).free / 1e9),
               found, heat.stage(state, found, at))


def decide(kind: str, now: Now, rules: dict, waited: float = 0) -> Answer:
    """The rules themselves. After the longest wait load and warmth do not hold any more: the Mac slows itself down, and work that never starts is worse. A hot Mac and a full disk do."""
    late, firm, soft, notes = waited >= rules["wait_minutes"] * 60, [], [], []
    if now.level is None and heat.MAC:
        notes.append("the Mac does not say how hot it is, only load and disk count")
    elif now.level is not None and rules["heat"][STAGES[now.stage]][kind] == "wait":
        cools = "" if now.level else ", it is cooling down"
        (firm if max(now.level, now.stage) >= heat.HOT else soft).append(("heat", f"the Mac is {STAGES[now.stage]}{cools}"))
    if kind != "render":
        for name, value, limits, over, under, what in (("load", now.load, rules["load_per_core"], True, soft, "load {:.1f} per core"), ("disk", now.disk, rules["free_disk_gb"], False, firm, "{:.0f} GB of disk free")):
            text = what.format(value)
            if value > limits[kind] if over else value < limits[kind]:
                under.append((name, f"{text}, the limit is {limits[kind]:g}"))
            elif value > limits["warn"] if over else value < limits["warn"]:
                notes.append(text)
    if late and soft and not firm:
        return Answer(True, [], [*notes, *(w for _, w in soft), f"but it has waited {rules['wait_minutes']:g} minutes"])
    return Answer(not firm and not soft, firm + soft, notes)


def ask(state: Path, kind: str, waited: float = 0, at: float | None = None, level=None) -> Answer:
    return decide(kind, now_is(state, at, level), machine_rules.load(state), waited)


# ---------------------------------------------------------------- for the person and the dispatcher


def shown(state: Path, now: float) -> dict:
    """The page's line: words, not numbers, or the page would be drawn anew every time."""
    limits, it = machine_rules.load(state)["load_per_core"], heat.said(state, now)
    busy, level = number("UML_LOAD_PER_CORE", load), it.get("level")
    word = "" if not it else "unknown" if level is None else "cooling" if not level and it["stage"] else heat.NAMES[level]
    held = heavy.holder(state)
    return {"load": "full" if busy > limits["agent"] else "busy" if busy > limits["warn"] else "light", "heat": word, "loud": level is not None and level >= heat.CRITICAL,
            "running": [{"what": held["what"], "run": held["run"]}] if held else [], "waits": heavy.waiting(state)}


def lines(state: Path, now: float) -> list[str]:
    """For `dispatch status`."""
    it = shown(state, now)
    hour = lambda at: time.strftime("%H:%M", time.localtime(at))  # noqa: E731
    name = lambda w: f"{w['run']} ({w['what']})" if w["run"] else w["what"]  # noqa: E731
    parts = [f"This computer: load {number('UML_LOAD_PER_CORE', load):.1f} per core", *([f"heat {'not known, only load counts' if it['heat'] == 'unknown' else it['heat']}"] if it["heat"] else []),
             *(f"heavy work now: {name(w)}" for w in it["running"]), *(f"waits ({w['why']}): {name(w)}" + ("" if w["why"] == "pause" else f", until {hour(w['until'])} at the latest") for w in it["waits"])]
    return [f"machine.json: {x}" for x in machine_rules.load(state)["wrong"]] + [" · ".join(parts)]


def events(state: Path, seen: dict, now: float) -> list[str]:
    """For the watcher: critical heat, once until it is normal again."""
    it = heat.said(state, now)
    if it and it["stage"] == heat.NORMAL:
        seen.pop("critical", None)
    if not it or (it["level"] or 0) < heat.CRITICAL or seen.get("critical"):
        return []
    seen["critical"] = True
    return ["the Mac is critically hot: no new agent and no heavy work starts, renders that can are paused. Tell the person at once, in one line; what helps is closing heavy programs of their own"]


def main(argv=None) -> int:
    import workshop
    argv = sys.argv[1:] if argv is None else argv
    argv, command = (argv[:argv.index("--")], argv[argv.index("--") + 1:]) if "--" in argv else (argv, [])
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("check", help="may it start now: one line, 0 or 75").add_argument("kind", choices=KINDS[:2])
    for name, about in (("run", "wait, take the heavy place and become the command after --"), ("take", "wait and take the heavy place for the script that calls this"),
                        ("pause", "between two frames of a render: wait while the Mac is hot"), ("release", "the script has finished its heavy part")):
        one = sub.add_parser(name, help=about)
        if name != "release":
            one.add_argument("--for", dest="what", default="heavy work", help="what it is, in plain words: the person reads it")
        if name in ("run", "take"):
            one.add_argument("--short", action="store_true", help="a couple of minutes at most: goes before the long ones that wait, one between two of them")
        if name in ("take", "release"):
            one.add_argument("--pid", type=int, default=os.getppid(), help="who holds the place; the caller by default")
        if name == "pause":
            one.add_argument("--check", action="store_true", help="do not wait: 75 — stop after this frame")
    sub.add_parser("rules", help="the table").add_argument("--set", nargs="+", default=[], metavar="NAME=VALUE", help="the person's own number; `name=` — back to the shipped one")
    args = parser.parse_args(argv)
    if (args.cmd == "run") != bool(command):
        parser.error("run --for \"<what>\" -- <command>")
    state, say = workshop.state_dir(), lambda text: print(text, file=sys.stderr, flush=True)
    if args.cmd == "check":
        answer = ask(state, args.kind)
        print(answer.line())
        return 0 if answer.go else LATER
    if args.cmd == "rules":
        if args.set and os.environ.get("UML_ROLE"):
            parser.error("a launched agent does not change the rules: the person or the dispatcher does")
        if args.set and (wrong := machine_rules.change(state, args.set)):
            parser.error("; ".join(wrong))
        print(json.dumps(machine_rules.load(state), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "release":
        heavy.release(state, args.pid)
        return 0
    if args.cmd is None:
        heat.look(state)
        print("\n".join(lines(state, time.time())))
        return 0
    what, run = " ".join(args.what.split())[:120] or "heavy work", os.environ.get("UML_RUN", "")
    if args.cmd == "pause":
        return heavy.pause(state, what, run, args.check, say=say)
    code = heavy.take(state, what, run, os.getpid() if args.cmd == "run" else args.pid, say=say, short=args.short)
    if code or args.cmd == "take":
        return code
    try:
        os.execvp(command[0], command)  # the same process: its signals, its exit code, and the place is free when it ends, however it ends
    except OSError as e:
        say(f"{command[0]}: {e.strerror}")
        return 127


if __name__ == "__main__":
    sys.exit(main())
