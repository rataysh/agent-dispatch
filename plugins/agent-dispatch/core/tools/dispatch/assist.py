#!/usr/bin/env python3
"""The helper's end of the connection: a process of this computer that calls the main one over ssh, hands over what happens here and does its orders (machines.py — why so).

    assist.py ensure <state>        start it if this computer is a helper and nobody is at work
    assist.py serve <state>         the process itself: one per state folder
    assist.py do <state> <order>    one order in a process of its own: a long check of a merge holds nothing up, a restart of `serve` breaks nothing off

It is started from the person's own session (a chat, a command), so the agents have the keychain and the folders as always. What the orders do — errands.py, what is told — helper_word.py.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import select
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import errands  # noqa: E402
import helper_word  # noqa: E402
import machines  # noqa: E402

HERE = Path(__file__).resolve().parent
SWEEP_AGAIN = 300.0
TICK = 3.0  # seconds between two words
ANSWER = 40.0  # so long the main computer may think
RETRY = (3.0, 5.0, 10.0, 20.0, 30.0)
SSH = ("-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3", "-o", "StrictHostKeyChecking=yes", "-o", "IdentitiesOnly=yes")


def folder(state: Path) -> Path:
    return Path(state) / "assist"


# ---------------------------------------------------------------- one process


def running(state: Path) -> bool:
    if not folder(state).is_dir():
        return False
    with open(folder(state) / "lock", "a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def ensure(paths) -> None:
    with contextlib.suppress(OSError):
        if machines.helper(paths.state) and not core.is_off(paths) and not running(paths.state):
            env = {k: v for k, v in os.environ.items() if k == "UML_LINK" or not k.startswith(("UML_", "CLAUDE_CODE_"))}
            subprocess.Popen([sys.executable, "-B", str(Path(paths.hub) / "tools/dispatch/assist.py"), "serve", str(paths.state)], cwd="/", env=env, start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def line(paths) -> str:
    """For `dispatch status` and `dispatch machines` on a helper."""
    me, it = machines.helper(paths.state), core.read_json(folder(paths.state) / "now.json", None) or {}
    head = f"This computer is the helper \"{me['name']}\" of {', '.join(me['to'])}"
    if core.is_off(paths):
        return f"{head}: switched off here, it takes no work. `dispatch on`"
    if not running(paths.state):
        return f"{head}: its process does not run. It starts with this command or with a chat in the person's folder: look again in a few seconds"
    if time.time() - (it.get("heard") or 0) < machines.QUIET:
        return f"{head}: connected" + (f"; the main one did not take: {'; '.join(it['refused'])}" if it.get("refused") else "")
    return f"{head}: NOT connected" + (f" since {machines.hour(it['heard'])}" if it.get("heard") else "") + f": {it.get('trouble') or 'no answer yet'}"


def code() -> tuple:
    out = []
    for path in sorted(HERE.glob("*.py")):
        with contextlib.suppress(OSError):
            st = path.stat()
            out.append((path.name, st.st_mtime_ns, st.st_ino))
    return tuple(out)


def begin(paths, path: Path):
    return subprocess.Popen([sys.executable, "-B", str(HERE / "assist.py"), "do", str(paths.state), str(path)], cwd="/", start_new_session=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------------------------------------------------------------- the connection


def command(me: dict, to: str) -> list[str]:
    if os.environ.get("UML_LINK"):  # tests: a process of this computer instead of ssh
        return json.loads(os.environ["UML_LINK"])
    return ["ssh", *SSH, "-i", str(Path(me["key"]).expanduser()), to, "link"]  # which command runs there, the main computer decides


class Line:
    """One question, one answer."""

    def __init__(self, argv: list[str], errors):
        self.errors = errors
        self.p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors)
        self.buf = b""

    def ask(self, data: dict, wait: float = ANSWER) -> dict:
        try:
            self.p.stdin.write(json.dumps(data, ensure_ascii=False).encode() + b"\n")
            self.p.stdin.flush()
        except (BrokenPipeError, OSError):
            pass  # what it said before it left is still to be read
        end = time.monotonic() + wait
        while b"\n" not in self.buf:
            if not select.select([self.p.stdout], [], [], max(0.0, end - time.monotonic()))[0]:
                raise ConnectionError("no answer")
            chunk = os.read(self.p.stdout.fileno(), 1 << 16)
            if not chunk:
                self.errors.seek(0)
                raise ConnectionError(core.clip(self.errors.read().decode(errors="replace"), 300) or "the connection is closed")
            self.buf += chunk
        text, self.buf = self.buf.split(b"\n", 1)
        answer = json.loads(text)
        if answer.get("error"):
            raise ConnectionError(f"the main computer refuses: {core.clip(answer['error'], 300)}")
        return answer

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self.p.stdin.close()
        self.p.terminate()
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.p.wait(5)
        self.p.stdout.close()


class Awake:
    """While agents work the computer does not fall asleep by itself. A closed lid is stronger."""

    def __init__(self):
        self.p = None

    def keep(self, live: bool) -> None:
        if live and (self.p is None or self.p.poll() is not None):
            with contextlib.suppress(OSError):
                self.p = subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif not live and self.p is not None:
            self.p.terminate()
            self.p.wait()
            self.p = None


def talk(paths, me: dict, line_: Line, own: dict, stay, note, awake: Awake, sh=None, sleep=time.sleep, wall=time.time) -> None:
    """While the connection lives. A break — ConnectionError."""
    word = helper_word.Word(sh or core.Shell(), paths, me)
    while stay():
        errands.work_off(paths, own, wall(), lambda path: begin(paths, path))
        # the results first, the state after them: whoever hears "started" finds the run
        results = {o["id"]: o["result"] for o in errands.ledger(paths.state) if o["state"] == "done"}
        said, told = word.say(wall())
        awake.keep(word.live)
        answer = line_.ask({**said, "results": results})
        word.told = told
        for id_ in answer.get("heard") or []:
            if id_ in results:
                path = errands.book(paths.state) / f"{id_}.json"
                core.write_json(path, {**(core.read_json(path, None) or {}), "state": "heard", "args": {}, "result": None})
        note(heard=wall(), trouble="", refused=answer.get("refused") or [])
        errands.take_orders(paths, answer.get("orders") or [], wall())
        with contextlib.suppress(core.Busy):
            errands.take_answers(paths, answer.get("answered") or [])
        errands.work_off(paths, own, wall(), lambda path: begin(paths, path))
        end = time.monotonic() + TICK
        while time.monotonic() < end and not any(p.poll() is not None for p in own.values()):
            sleep(0.2)


def upkeep(paths, sweeper: list) -> None:
    """What the dispatcher's watcher does on the main computer."""
    import cleanup
    import starts
    starts.ensure(paths)
    due = time.time() - float((core.read_json(cleanup.report_file(paths), None) or {}).get("at") or 0) >= cleanup.SWEEP_SEC
    if due and not (sweeper and (sweeper[0].poll() is None or time.monotonic() - sweeper[1] < SWEEP_AGAIN)):  # one that could not finish leaves no mark
        sweeper[:] = [subprocess.Popen([sys.executable, "-B", str(HERE / "assist.py"), "sweep", str(paths.state)], cwd="/", stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL), time.monotonic()]


def serve(paths, sleep=time.sleep) -> int:
    folder(paths.state).mkdir(mode=0o700, parents=True, exist_ok=True)
    made, own, sweeper, awake, tries = code(), {}, [], Awake(), 0
    try:
        with core.file_lock(folder(paths.state) / "lock", wait=2):
            me = machines.helper(paths.state)

            def stay() -> bool:
                upkeep(paths, sweeper)
                return bool(me) and machines.helper(paths.state) == me and not core.is_off(paths) and paths.runs.is_dir() and code() == made

            def note(**kv) -> None:
                core.write_json(folder(paths.state) / "now.json", {**(core.read_json(folder(paths.state) / "now.json", None) or {}), **kv, "pid": os.getpid()})
            while stay():
                to = me["to"][tries % len(me["to"])]
                with tempfile.TemporaryFile() as errors:
                    line_, heard = None, []

                    def told(to=to, answers=heard, **kv) -> None:
                        answers.append(to)
                        note(**kv)
                    try:
                        line_ = Line(command(me, to), errors)
                        talk(paths, me, line_, own, stay, told, awake, sleep=sleep)
                    except (ConnectionError, ValueError, OSError, AttributeError) as e:
                        note(trouble=f"{to}: {core.clip(str(e), 300)}")
                        tries = tries if heard else tries + 1  # the address that worked is tried again first
                        pause = RETRY[0 if heard else min(tries, len(RETRY)) - 1]
                        end = time.monotonic() + pause
                        while time.monotonic() < end and stay():
                            errands.work_off(paths, own, time.time(), lambda path: begin(paths, path))
                            sleep(1.0)
                    finally:
                        if line_:
                            line_.close()
            awake.keep(False)
    except core.Busy:
        return 0
    now = machines.helper(paths.state)
    if now and not core.is_off(paths) and paths.runs.is_dir() and (code() != made or now != me) and (HERE / "assist.py").is_file():  # updated, or joined anew: go on with that; the orders under way are processes of their own
        while made != (made := code()):
            sleep(2.0)  # the engine is still being written
        os.execv(sys.executable, [sys.executable, "-B", str(HERE / "assist.py"), "serve", str(paths.state)])
    return 0


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] not in ("ensure", "serve", "do", "sweep"):
        print("assist: a person needs `dispatch machines`", file=sys.stderr)
        return 2
    state = Path(argv[1])
    paths = core.Paths(state=state, hub=state / "core" if argv[0] == "ensure" else None)
    if argv[0] == "ensure":
        ensure(paths)
    elif argv[0] == "serve":
        return serve(paths)
    elif argv[0] == "do":
        return errands.do(paths, Path(argv[2]))
    else:
        import cleanup
        sh = core.Shell()
        with contextlib.suppress(core.DispatchError):
            cleanup.sweep_if_due(sh, paths, core.snapshot(sh))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
