"""Orders from the main computer to a helper: start, send, stop, a consent, a merge… Everything about a run is done where the run is.

An order is a file `<state>/machines/<name>/orders/<id>.json`; link.py hands it over at the helper's next word, a few seconds later, and brings the result back
the same way. Its id makes it happen once: a broken connection hands it over again, and the helper answers from its own record (assist.py).
What was not handed over in time is taken back, so nothing begins hours later when a laptop wakes up.
"""
from __future__ import annotations

import contextlib
import secrets
import time
from pathlib import Path

import dispatch_core as core
import machines

WAIT = {"start": 420.0, "merge": 3900.0, "stop": 120.0}  # seconds for the result; the others — USUAL
USUAL = 60.0
HAND = 25.0  # so long an order may lie here before the helper takes it
KEEP = 3600.0  # a result nobody waits for any more
STEP = 0.3


class NotTaken(core.DispatchError):
    """The helper has not begun it and will not."""


def folder(state: Path, name: str) -> Path:
    return machines.folder(state) / name / "orders"


def lock(state: Path, name: str):
    return core.file_lock(folder(state, name) / "lock", wait=10)


def waiting(state: Path, name: str) -> list[dict]:
    """Not finished ones, the earliest first."""
    found = [core.read_json(p, None) for p in folder(state, name).glob("*.json")]
    return sorted((o for o in found if isinstance(o, dict) and o.get("state") in ("new", "sent")), key=lambda o: o["at"])


def hand_over(state: Path, name: str, now: float) -> list[dict]:
    """For link.py: all that has no result yet, also what was handed over before a break. age — so that the helper does not begin an old one."""
    if not folder(state, name).is_dir():
        return []
    out = []
    with lock(state, name):
        for o in waiting(state, name):
            path = folder(state, name) / f"{o['id']}.json"
            if o["state"] == "new" and now - o["at"] > HAND + 5:  # whoever gave it is gone without taking it back
                path.unlink(missing_ok=True)
                continue
            if o["state"] == "new":
                core.write_json(path, {**o, "state": "sent"})
            out.append({"id": o["id"], "what": o["what"], "args": o["args"], "age": max(0.0, now - o["at"])})
    return out


def finish(state: Path, name: str, id_: str, result: dict) -> None:
    """The helper's result; an order nobody knows any more is only confirmed."""
    path = folder(state, name) / f"{id_}.json"
    with lock(state, name):
        o = core.read_json(path, None)
        if isinstance(o, dict) and o.get("state") != "done":
            core.write_json(path, {**o, "state": "done", "result": result, "done_at": time.time()})
        for old in folder(state, name).glob("*.json"):
            was = core.read_json(old, None) or {}
            if was.get("state") == "done" and time.time() - was.get("done_at", 0) > KEEP:
                old.unlink(missing_ok=True)


def do(paths, name: str, what: str, args: dict, clock=time.monotonic, sleep=time.sleep):
    """Give the order and wait for its result. A refusal there is a refusal here, in the same words."""
    core.require_on(paths)
    if not machines.connected(paths.state, name):
        at = machines.seen(paths.state, name)
        raise NotTaken(f"computer {name} is not connected{f' since {machines.hour(at)}' if at else ''}, nothing was done: is it asleep or out of the network? There: `dispatch machines`")
    id_, began = f"{int(time.time())}-{secrets.token_hex(6)}", clock()
    path = folder(paths.state, name) / f"{id_}.json"
    with lock(paths.state, name):
        core.write_json(path, {"id": id_, "what": what, "args": args, "state": "new", "at": time.time()})
    while True:
        o = core.read_json(path, None) or {}
        if o.get("state") == "done":
            path.unlink(missing_ok=True)
            return answer(name, o.get("result") or {})
        late = clock() - began
        if o.get("state") == "new" and late > HAND:
            with lock(paths.state, name):
                if (core.read_json(path, None) or {}).get("state") == "new":
                    path.unlink(missing_ok=True)
                    raise NotTaken(f"computer {name} did not take the order, it is taken back: nothing was done. There: `dispatch machines`")
        if o.get("state") == "sent" and not machines.connected(paths.state, name):
            raise core.DispatchError(f"computer {name} took the order ({what}) and then the connection broke. It may be done: look at `dispatch status` when it is back, before you repeat it")
        if late > WAIT.get(what, USUAL):
            raise core.DispatchError(f"computer {name} took the order ({what}) and has not answered yet. It may still be done: look at `dispatch status` before you repeat it")
        sleep(STEP)


def answer(name: str, result: dict):
    if result.get("ok"):
        return result.get("value")
    said = f"{name}: {result.get('error') or 'no explanation'}"
    raise core.NotNow(said) if result.get("later") else core.DispatchError(said)


def start(paths, name: str, args: dict, named: bool = True) -> dict:
    """The run's record: link.py has written it down before the result. named — the person or the dispatcher chose this computer; otherwise one that has just fallen asleep is no reason to fail: the start waits."""
    try:
        return core.load_run(paths, do(paths, name, "start", args))
    except NotTaken as e:
        if named:
            raise
        raise core.NotNow(str(e)) from e


def of_run(paths, run: dict, what: str, **args):
    return do(paths, run["machine"], what, {"run": run["run_id"], **args})


def nudge(paths, run: dict, text: str) -> None:
    """The watcher's reminder: it does not stand and wait for the answer."""
    if machines.away(paths.state, run):
        raise core.DispatchError(f"{run['machine']} is not connected")
    id_ = f"{int(time.time())}-{secrets.token_hex(6)}"
    with contextlib.suppress(OSError), lock(paths.state, run["machine"]):
        core.write_json(folder(paths.state, run["machine"]) / f"{id_}.json", {"id": id_, "what": "send", "args": {"run": run["run_id"], "text": text}, "state": "new", "at": time.time()})
