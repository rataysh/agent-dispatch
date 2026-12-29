"""`dispatch machines check`: is this computer ready to be left, or to take over. It only looks: the same list on the old computer before the move and on the new one after it."""
from __future__ import annotations

import os
import plistlib
import re
import shutil
import subprocess
from pathlib import Path

import dispatch_core as core
import machines
import switch

GB = 1024 ** 3


def out(*argv: str, timeout: float = 20) -> str:
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"})
        return done.stdout.strip() if done.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def programs() -> list[tuple]:
    rows = []
    for name, why, need in (("git", "every project", True), ("python3", "the dispatcher itself, 3.12 or newer", True), ("claude", "the agents", True), ("cargo", "builds the terminals of the agents once", False),
                            ("gh", "GitHub", False), ("codex", "agents of another program", False), ("tailscale", "the board on the phone, the second computer", False)):
        at = shutil.which(name)
        rows.append((bool(at), name, f"{out(at, '--version', timeout=10).splitlines()[0] if at and out(at, '--version', timeout=10) else at}" if at else f"not found: {why}") if at or need else (None, name, f"not found: {why}"))
    return rows


def folder_state(clone: Path) -> tuple[bool | None, str]:
    """Work that is only on this computer: a move by copying takes it along, a move by git does not."""
    if not (clone / ".git").exists():
        return False, f"no repository in {clone}"
    changed = len(out("git", "-C", str(clone), "status", "--porcelain").splitlines())
    ahead = len(out("git", "-C", str(clone), "log", "--branches", "--not", "--remotes", "--format=%h").splitlines())
    said = [*([f"{changed} files are not committed"] if changed else []), *([f"{ahead} commits are only here"] if ahead else [])]
    return (None, "; ".join(said) + ": they come along with a copy of the disk, not with git") if said else (True, "all is on the server")


def projects(paths) -> list[tuple]:
    try:
        table, plain = core.repos.table(paths.hub), core.plain.table(paths.hub)
    except core.repos.Broken as e:
        return [(False, "list of projects", str(e))]
    rows, seen = [], set()
    for name, home in sorted(table.items()):
        try:
            core.repos.require_ready(home)
            ready = ""
        except core.repos.Broken as e:
            ready = str(e)
        if ready:
            rows.append((False, name, ready))
        elif home.clone not in seen:
            seen.add(home.clone)
            ok, said = folder_state(home.clone)
            rows.append((ok, home.repo, said))
    for name, where in sorted(plain.items()):
        rows.append((Path(where).is_dir(), name, "an ordinary folder: it is only on this computer, git does not bring it" if Path(where).is_dir() else f"no folder {where}"))
    return rows


def after_power_failure(autorestart: str | None) -> tuple:
    """Turned on is not at work: with FileVault the disk stays locked until a person types the password."""
    name = "after a power failure"
    if autorestart != "1":
        return None if autorestart is None else False, name, "stays off: for a main computer switch the start on, System Settings → Energy"
    vault = out("fdesetup", "status")
    if vault.startswith("FileVault is On"):
        return None, name, "turns on by itself, but waits for the password, since FileVault is on: no agent works until a person types it at this Mac"
    if vault.startswith("FileVault is Off"):
        return True, name, "turns on by itself"
    return None, name, "turns on by itself; FileVault did not answer: if it is on, the Mac waits for the password and no agent works"


def sleeps() -> list[tuple]:
    """A main computer that falls asleep takes the chat, the board and the agents with it."""
    if not shutil.which("pmset"):
        return []
    said = re.search(r"AC Power:(.*?)(?:\n\S|\Z)", out("pmset", "-g", "custom") + "\n", re.S)
    values = dict(re.findall(r"^\s*(\w+)\s+(\d+)\s*$", said[1], re.M)) if said else {}
    return [(None if values.get("sleep") is None else values["sleep"] == "0", "sleep on power", {"0": "does not fall asleep by itself"}.get(values.get("sleep"), "it falls asleep: on the main computer switch it off, System Settings → Energy")),
            after_power_failure(values.get("autorestart"))]


def disk(paths) -> list[tuple]:
    free = shutil.disk_usage(paths.state if paths.state.exists() else Path.home()).free / GB
    return [(free > 60, "free disk", f"{free:.0f} GB" + ("" if free > 60 else ": little for copies of agents"))]


def work(paths) -> list[tuple]:
    try:
        snap = core.snapshot(core.Shell())
    except core.DispatchError as e:
        return [(None, "agents", f"the terminals do not answer: {e}")]
    live = [r for r in core.load_runs(paths) if core.run_live(paths, r, snap)]
    unmerged = [r["run_id"] for r in live if core.said_state(core.read_status(paths, r["run_id"])) == "done"]
    return [(not live, "agents", f"{len(live)} not finished: {', '.join(r['run_id'] for r in live[:8])}. A terminal does not move: before the move they finish or are stopped" if live else "none is working"),
            *([(None, "of them done, not closed", ", ".join(unmerged[:8]))] if unmerged else []),
            (None, "dispatcher", "switched off" if switch.off(paths.state) else "switched on: before the state is copied — `dispatch off`, after the move only one computer has it on")]


def scheduled(folder: Path | None = None) -> list[tuple]:
    """The person's own jobs of launchd: a copy of the disk takes them along, and then two computers do the same, a publication too."""
    rows = []
    for at in sorted((folder or Path.home() / "Library/LaunchAgents").glob("*.plist")):
        try:
            job = plistlib.loads(at.read_bytes())
            args = [str(a) for a in job.get("ProgramArguments") or [job.get("Program", "")]]
        except (OSError, ValueError, AttributeError, plistlib.InvalidFileException):
            continue
        if any(a.startswith(f"{Path.home()}/") and not a.startswith(f"{Path.home()}/Library/") for a in args):
            rows.append((None, at.stem, "runs by itself: after a copy only one computer may have it on, otherwise it is done twice"))
    return rows


def places(paths) -> list[tuple]:
    """Paths in the state are whole ones: another name of the user breaks them."""
    data = core.read_json(paths.hub / core.workshop.FILE, None) or {}
    home, rows = str(Path.home()), []
    mark = core.engine.info(paths.hub) or {}
    for what, where in (("the person's folder", mark.get("home")), ("copies of agents", data.get("copies")), ("state", str(paths.state))):
        if where:
            at = Path(where).expanduser()
            rows.append((at.is_dir() if what != "copies of agents" else True if at.is_dir() else None, what, str(at) + ("" if at.is_dir() else " — not there") + ("" if str(at).startswith(home) else " — outside the home folder of this user")))
    return rows


def report(paths) -> list[str]:
    sign = {True: "ok", False: "NOT READY", None: "look"}
    parts = (("This computer", [(None, "version", machines.version(paths) or "a workshop of its own"), *disk(paths), *sleeps()]), ("Programs", programs()), ("Folders", places(paths)), ("Projects", projects(paths)), ("Jobs by schedule", scheduled()), ("Work now", work(paths)))
    out_, bad = [], 0
    for head, rows in parts:
        out_ += [f"## {head}", *(f"- {sign[ok]} · {name}: {said}" for ok, name, said in rows)]
        bad += sum(ok is False for ok, _, _ in rows)
    return [*out_, "", f"NOT READY: {bad}" if bad else "Nothing is in the way.", "Not seen from here: sign-ins of the programs, the keychain, permissions of macOS. They are checked by one small task."]
