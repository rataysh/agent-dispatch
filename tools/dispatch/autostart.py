"""The helper's process starts by itself: a job of launchd in the person's own session (a LaunchAgent), so its agents have the keychain as from a chat.

It starts after sign-in and again after a crash. It is there only while this computer is a helper and switched on: `dispatch off`, `dispatch machines leave` and removing the
plugin take it away, and it takes itself away if the state folder is gone. Where launchd is not to be had (another system, a session over ssh) the process starts as before, from a chat.
"""
from __future__ import annotations

import contextlib
import os
import plistlib
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import dispatch_core as core
import machines
import workshop

KEPT = "UML_KEPT"  # this process is the job itself
ENV = ("PATH", "LANG", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "UML_LINK", "UML_LAUNCH_AGENTS", "UML_PAGE", "UML_WORKTREES", "AGENT_TERM_BIN")
LEAVES = 8.0  # so long the process may take to say goodbye
# $1 python, $2 the workshop, $3 the state, $4 this job's file, $5 its name. It stands outside the tool on purpose: an update that broke off in the middle is finished before the code runs.
SCRIPT = '''if [ ! -f "$3/helper.json" ] || [ ! -f "$2/tools/dispatch/assist.py" ]; then rm -f "$4"; launchctl bootout "gui/$(id -u)/$5"; exit 0; fi
py=$1; [ -x "$py" ] || py=python3
log=$3/assist/errors.log; mkdir -p "$3/assist"; [ -f "$log" ] && tail -c 20000 "$log" > "$log.old"; : > "$log"
again=$(cat "$3/core.unfinished" 2>/dev/null)
if [ -n "$again" ] && [ -f "$again" ]; then UML_STATE=$3 "$py" -B "$again" refresh < /dev/null >> "$log" 2>&1; fi
exec "$py" -B "$2/tools/dispatch/assist.py" serve "$3" 2>> "$log"
'''


def label(state: Path) -> str:
    return f"{workshop.BASE}.link.{re.sub(r'[^A-Za-z0-9-]+', '-', Path(state).name)}"


def file(state: Path) -> Path:
    return Path(os.environ.get("UML_LAUNCH_AGENTS") or Path.home() / "Library/LaunchAgents") / f"{label(state)}.plist"


def possible(state: Path) -> bool:
    """A state on another disk may not be there at sign-in; and a test never touches the person's own jobs."""
    if sys.platform != "darwin" or not shutil.which("launchctl"):
        return False
    return bool(os.environ.get("UML_LAUNCH_AGENTS")) or not os.environ.get("UML_LINK") and Path.home() in Path(state).resolve().parents


def ctl(*args: str) -> tuple[int, str]:
    try:
        done = subprocess.run(["launchctl", *args], capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
        return done.returncode, done.stdout + done.stderr
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)


def domain() -> str:
    return f"gui/{os.getuid()}"


def fits(python: str) -> bool:
    """It is there and new enough for the tool."""
    try:
        return subprocess.run([python, "-c", "import sys; sys.exit(sys.version_info < (3, 10))"], capture_output=True, timeout=20, stdin=subprocess.DEVNULL).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def job(paths) -> dict:
    """The code is always of the main copy: a command may come from an agent's copy, and that is removed with the agent."""
    python = shutil.which("python3") or sys.executable
    if os.path.realpath(python) != os.path.realpath(sys.executable):  # another one may be too old
        python = sys.executable
    env = {k: os.environ[k] for k in ENV if os.environ.get(k)}
    with contextlib.suppress(OSError, ValueError, AttributeError, plistlib.InvalidFileException):
        had = plistlib.loads(file(paths.state).read_bytes())  # every chat has a PATH of its own: the first one that finds the agents' program stays
        old = had.get("EnvironmentVariables") or {}
        if shutil.which("claude", path=old.get("PATH", "")) or not shutil.which("claude"):
            env = {k: v for k, v in old.items() if k != KEPT}
        before = had["ProgramArguments"][4]  # and a python of its own: another one is no reason to cut the connection
        if before != python and (fits(before) or os.access(before, os.X_OK) and not fits(python)):
            python = before
    return {"Label": label(paths.state), "ProgramArguments": ["/bin/sh", "-c", SCRIPT, workshop.BASE, python, str(workshop.main_copy(paths.hub)), str(paths.state), str(file(paths.state)), label(paths.state)],
            "RunAtLoad": True, "KeepAlive": {"SuccessfulExit": False}, "ThrottleInterval": 10, "WorkingDirectory": "/", "EnvironmentVariables": {**env, KEPT: "1"},
            "ProcessType": "Interactive",  # otherwise macOS slows down everything it starts, the agents too
            "AbandonProcessGroup": True}  # orders under way outlive it


def ensure(paths, mine: bool = False) -> bool:
    """True — launchd keeps the process. mine — asked by the job itself: a changed file counts from the next sign-in, it does not cut itself off."""
    if not possible(paths.state):
        return False
    try:
        with core.file_lock(paths.state / "assist/job.lock", wait=20):
            at, data = file(paths.state), plistlib.dumps(job(paths))
            there = at.is_file()
            changed = not there or at.read_bytes() != data
            if changed:
                at.parent.mkdir(parents=True, exist_ok=True)
                tmp = at.with_suffix(".new")
                tmp.write_bytes(data)
                tmp.replace(at)
            if mine or os.environ.get(KEPT):
                return True
            code, said = ctl("print", f"{domain()}/{label(paths.state)}")
            if code == 0 and changed:
                ctl("bootout", f"{domain()}/{label(paths.state)}")
                code = 1
            if code != 0:
                for _ in range(10):  # the old one may be leaving still
                    if (code := ctl("bootstrap", domain(), str(at))[0]) == 0:
                        break
                    time.sleep(0.5)
            elif "state = running" not in said:
                ctl("kickstart", f"{domain()}/{label(paths.state)}")
            if code != 0 and not there:  # one that was there before may only be out of reach from here (a sandbox)
                at.unlink(missing_ok=True)
            return code == 0
    except (OSError, core.DispatchError):
        return False


def installed(paths) -> bool:
    return possible(paths.state) and file(paths.state).is_file()


def remove(paths, mine: bool = False, running=lambda: False) -> None:
    """The file goes first: nothing starts it again. Then its process may say goodbye."""
    if not possible(paths.state):
        return
    with contextlib.suppress(OSError):
        file(paths.state).unlink(missing_ok=True)
    end = time.monotonic() + LEAVES
    while not mine and running() and time.monotonic() < end:
        time.sleep(0.2)
    if ctl("print", f"{domain()}/{label(paths.state)}")[0] == 0:
        ctl("bootout", f"{domain()}/{label(paths.state)}")


def line(paths) -> str:
    if installed(paths):
        return "; it starts by itself after sign-in"
    return "; it does NOT start by itself after a restart: `dispatch machines`, run in the Terminal of this computer, sets that up" if possible(paths.state) and machines.helper(paths.state) else ""
