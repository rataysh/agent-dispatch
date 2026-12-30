"""A helper updates the plugin by itself: by the main computer's order, or when the main one has a newer version.

The order carries nothing: no address, no version, no code. What is updated and from where is only what the person installed on this computer: Claude Code is asked
(`claude plugin list --json`) and told to update that (`claude plugin marketplace update`, `claude plugin update`). Its own background update
(https://code.claude.com/docs/en/plugins/loading) works only in an open chat and is off for a catalogue like ours, so it is not enough here.

`<state>/assist/renew.json` — how it stands: asked → working → done | failed; `place.json` — what is installed. There is no hook for uninstalling, so the helper
looks at the list from time to time: not there twice in a row — removed. A copy into the engine that broke off: engine.UNFINISHED, autostart.SCRIPT and `settle`.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import dispatch_core as core
import engine
import errands
import machines
import personal
import switch
import workshop

AGAIN = 1800.0  # nothing newer yet, or it did not work: the next try by itself
LOOK = 3600.0  # how often the list of plugins is asked without a reason
SURE = 20.0  # gone from the list: look once more
YOUNG = 600.0  # an agent that has not reported yet is starting; later its program simply does not report
TRIES = 3
LONGEST = 3600.0  # an update never takes so long: after a restart of the computer its number may belong to another program
SAID = 24 * 3600.0
HERE = Path(__file__).resolve().parent


class Wrong(Exception):
    """In plain words."""


def file(state: Path, name: str = "renew") -> Path:
    return Path(state) / "assist" / f"{name}.json"


def read(state: Path, name: str = "renew") -> dict:
    data = core.read_json(file(state, name), None)
    return data if isinstance(data, dict) else {}


def write(state: Path, /, **kv) -> None:
    core.write_json(file(state), {**read(state), **kv})


def number(version) -> tuple[int, ...]:
    return tuple(map(int, version.split("."))) if re.fullmatch(r"\d{1,6}(\.\d{1,6}){1,3}", str(version or "")) else ()


def newer(a, b) -> bool:
    return bool(number(a) and number(b)) and number(a) > number(b)


# ---------------------------------------------------------------- what is installed


def told(argv: list[str], cwd: str = "/", timeout: float = 300) -> str:
    """The program of the person's plugins; its last line is the answer."""
    env = {**{k: v for k, v in os.environ.items() if not k.startswith(("UML_", "CLAUDE_CODE_")) and k != "CLAUDECODE"}, "GIT_TERMINAL_PROMPT": "0"}
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, env=env, cwd=cwd if Path(cwd).is_dir() else "/")
    except FileNotFoundError as e:
        raise Wrong("the program claude is not found on this computer") from e
    except (OSError, subprocess.SubprocessError) as e:
        raise Wrong(f"{' '.join(argv[:4])}: {core.clip(str(e), 200)}") from e
    if done.returncode != 0:
        said = (done.stdout.strip().splitlines() or [""])[-1]
        with contextlib.suppress(ValueError, AttributeError):
            said = json.loads(said).get("message") or said
        raise Wrong(f"{' '.join(argv[:4])}: {core.clip(said or done.stderr or f'code {done.returncode}', 300)}")
    return done.stdout


def look(paths) -> list[dict]:
    """Our plugin in Claude Code, and the mark of it for `gone`."""
    try:
        listed = json.loads(told(["claude", "plugin", "list", "--json"], timeout=60))
        found = [p for p in listed if isinstance(p, dict) and re.fullmatch(rf"{workshop.BASE}@[\w.-]+", str(p.get("id"))) and isinstance(p.get("installPath"), str)]
    except (ValueError, TypeError) as e:
        raise Wrong("claude plugin list --json: the answer is not understood, update Claude Code") from e
    was = read(paths.state, "place")
    codex = read(paths.state, "codex").get("path")  # a chat of Codex has run it from there; an update there changes the last folder only
    ever = bool(found or codex) or was.get("ever") is True
    there = bool(found) or bool(codex) and Path(codex).parent.is_dir()
    core.write_json(file(paths.state, "place"), {"at": time.time(), "ever": ever, "missing": 0 if there or not ever else int(was.get("missing") or 0) + 1, "paths": [p["installPath"] for p in found]})
    return found


def tool_of(entry: dict) -> Path | None:
    return next((at for at in (Path(str(entry.get(k) or "/nonexistent")) / "core" for k in ("installPath", "readFromFolder")) if (at / "tools/dispatch/engine.py").is_file()), None)


# ---------------------------------------------------------------- the update


def ask(paths, args: dict) -> str:
    """The order of the main computer."""
    if args:
        raise core.DispatchError("the order to update carries nothing: this computer takes the plugin only from where it was installed")
    if not engine.info(paths.hub):
        raise core.DispatchError("this computer works from a clone of the repository, not from the plugin: it is updated by git there")
    if read(paths.state).get("state") != "working":
        write(paths.state, state="asked", tries=0, waits="", at=time.time())
    return f"version {machines.version(paths)} there; it takes the new one from where the plugin was installed as soon as no agent works, and connects again by itself. `dispatch machines` shows it"


def hint(paths, version) -> None:
    """The main computer has said its version."""
    it = read(paths.state)
    if engine.info(paths.hub) and newer(version, machines.version(paths)) and it.get("state") not in ("asked", "working") and time.time() >= it.get("next", 0):
        write(paths.state, state="asked", tries=0, waits="", at=time.time())


def under_way(state: Path) -> bool:
    it = read(state)
    if it.get("state") != "working" or not it.get("pid") or time.time() - (it.get("at") or 0) > LONGEST:
        return False
    with contextlib.suppress(OSError):
        os.waitpid(it["pid"], os.WNOHANG)  # begun by this very process before it started itself again
    return core.pid_alive(it["pid"])


def put_in(paths, source: Path) -> str:
    """That version goes into the engine by its own code."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE_CODE_") and k != "UML_ROLE"}
    done = subprocess.run([sys.executable, "-B", str(source / "tools/dispatch/engine.py"), "refresh"], capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL, env={**env, "UML_STATE": str(paths.state)}, cwd="/")
    return core.clip(done.stdout + done.stderr, 300)


def do(paths) -> int:
    """In a process of its own: it may be cut off anywhere, then it is begun again."""
    was, failed = machines.version(paths), []

    def tries(argv: list[str], cwd: str = "/") -> None:  # one of several installations may be of a folder that is gone: the others go on
        try:
            told(argv, cwd)
        except Wrong as e:
            failed.append(str(e))
    try:
        if not (found := look(paths)):
            raise Wrong("the plugin is not in Claude Code of this computer. Installed for Codex only — there `codex plugin marketplace upgrade` and `codex plugin add`, then a new chat")
        for market in dict.fromkeys(p["id"].split("@", 1)[1] for p in found):
            tries(["claude", "plugin", "marketplace", "update", market])
        for p in found:
            tries(["claude", "plugin", "update", p["id"], "--scope", str(p.get("scope") or "user")], cwd=str(p.get("projectPath") or "/"))
        best = max(look(paths), key=lambda p: number(p.get("version")), default={})
        if newer(best.get("version"), was):
            if not (source := tool_of(best)):
                raise Wrong(f"version {best.get('version')} is installed, but its files are not there")
            said = put_in(paths, source)
            if (now := machines.version(paths)) != best["version"]:
                raise Wrong(f"version {best['version']} is installed, but the working copy stays at {now}: {said or 'no explanation'}")
        elif failed:
            raise Wrong("; ".join(failed))
        write(paths.state, state="done", said="", **{"from": was, "to": machines.version(paths)}, at=time.time(), next=time.time() + AGAIN)
    except (Wrong, OSError, subprocess.SubprocessError) as e:
        write(paths.state, state="failed", said=str(e), at=time.time(), next=time.time() + AGAIN)
    return 0


def text(paths) -> str:
    """For `dispatch machines` on both computers."""
    it = read(paths.state)
    state = it.get("state")
    if state == "asked":
        return "an update waits" + (f" until this is over: {it['waits']}" if it.get("waits") else ", it begins in a moment")
    if state == "working":
        return "the update is under way"
    if state == "failed":
        return f"the update did not work: {it.get('said')}. The next try by itself at {machines.hour(it.get('next') or 0)}"
    if state == "done" and time.time() - it.get("at", 0) < SAID:
        return f"updated itself from {it['from']} to {it['to']} at {machines.hour(it['at'])}" if it.get("from") != it.get("to") else f"looked at {machines.hour(it['at'])}: where the plugin was installed from there is nothing newer than {it.get('to')}"
    return ""


class Keeper:
    """The part of the helper's process: begins an update at a quiet moment, notices that the plugin is gone."""

    def __init__(self, paths):
        self.paths, self.child, self.seen, self.version = paths, None, self.listed(), machines.version(paths)
        if (place := read(paths.state, "place")).get("missing", 0) >= 2:  # somebody has started it again: perhaps the plugin is back
            core.write_json(file(paths.state, "place"), {**place, "missing": 1, "at": 0})

    @staticmethod
    def listed() -> float:
        """When Claude Code last changed its list. Only the time: what is inside is its own business."""
        with contextlib.suppress(OSError):
            return (switch.config_dir() / "plugins/installed_plugins.json").stat().st_mtime
        return 0.0

    def begin(self, what: str):
        self.child = subprocess.Popen([sys.executable, "-B", str(HERE / "assist.py"), what, str(self.paths.state)], cwd="/", start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return self.child

    def idle(self) -> bool:
        return self.child is None or self.child.poll() is not None

    def gone(self) -> bool:
        """The person removed the plugin."""
        if not engine.info(self.paths.hub):
            return False
        place, now = read(self.paths.state, "place"), time.time()
        if place.get("missing", 0) >= 2:
            return True
        changed = self.listed()
        due = changed != self.seen or now - place.get("at", 0) > (SURE if place.get("missing") else LOOK)
        if due and self.idle() and not under_way(self.paths.state) and shutil.which("claude"):
            self.seen = changed
            self.begin("place")
        return False

    def step(self, working: list[str] | None) -> None:
        """working — the agents at work; None — not known."""
        it, state = read(self.paths.state), self.paths.state
        if it.get("state") == "working" and self.idle() and not under_way(state):  # cut off in the middle
            again = it.get("tries", 0) < TRIES
            write(state, state="asked" if again else "failed", said="it broke off in the middle three times", next=time.time() + AGAIN)
            return
        if it.get("state") != "asked" or not self.idle():
            return
        import heavy
        orders = [o["what"] for o in errands.ledger(state) if o["state"] == "begun" and o["what"] in errands.BIG]
        held = heavy.holder(state)
        waits = "it is not known what the agents do" if working is None else ", ".join([*working, *(f"the order {o}" for o in orders), *([held["what"]] if held else [])])
        if waits:
            if waits != it.get("waits"):
                write(state, waits=waits)
            return
        write(state, state="working", tries=it.get("tries", 0) + 1, pid=None, waits="", at=time.time())
        write(state, pid=self.begin("renew").pid)


# ---------------------------------------------------------------- into the engine


def refresh(at: Path, source: Path, codex: bool = False) -> None:
    """A chat has started, or an update brought another version: this version of the tool goes into the engine."""
    import codex_wake
    have, version = engine.info(at) or {}, personal.version_of(source)
    if codex and machines.helper(at.parent):
        core.write_json(file(at.parent, "codex"), {"path": str(source.parent)})
    unfinished = (at.parent / engine.UNFINISHED).exists()
    # an old chat on a helper still has the version it was opened with: it does not bring that one back
    old = machines.helper(at.parent) and newer(have.get("version"), version) and str(source.parent) not in (read(at.parent, "place").get("paths") or [str(source.parent)])
    if (unfinished or (have.get("version"), have.get("build")) != (version, personal.build_of(source))) and not old:
        engine.sync(at, source, version)
    codex_wake.keep_both(at.parent)


def settle(paths, made: tuple, code, version: str = "", sleep=time.sleep, wait: float = 120.0) -> None:
    """Before the process goes on with new code: the copy is whole. One that broke off is finished here, and the version that worked until now comes back if a chat opened
    with an older one has put that in: the code of such a version asks nobody. An old one the person has installed stays."""
    left, end = paths.state / engine.UNFINISHED, time.monotonic() + wait
    while made != (made := code()) or left.exists() and time.monotonic() < end:
        sleep(2.0)
    with contextlib.suppress(OSError, subprocess.SubprocessError, UnicodeDecodeError):
        if left.exists() and Path(again := left.read_text(encoding="utf-8").strip()).is_file():
            subprocess.run([sys.executable, "-B", again, "refresh"], capture_output=True, timeout=300, stdin=subprocess.DEVNULL, env={**os.environ, "UML_STATE": str(paths.state)}, cwd="/")
    if newer(version, machines.version(paths)) and shutil.which("claude"):
        with contextlib.suppress(Wrong, OSError, subprocess.SubprocessError):
            best = max(look(paths), key=lambda p: number(p.get("version")), default={})
            if newer(best.get("version"), machines.version(paths)) and (source := tool_of(best)):
                put_in(paths, source)
