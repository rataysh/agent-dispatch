"""`dispatch machines`: which computers work together, how a second one joins, is let in, leaves. The guide for the person — MACHINES.md.

Keys, sign-ins and the switches of macOS are the person's: these commands print what to do and write only into the state folder.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import time
from pathlib import Path

import autostart
import dispatch_core as core
import errands
import orders
import machines
import workshop

KEY = re.compile(r"(ssh-ed25519|ecdsa-sha2-nistp256|ssh-rsa|sk-ssh-ed25519@openssh\.com) ([A-Za-z0-9+/]{40,}={0,3})( .*)?")
TO = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*@[A-Za-z0-9][A-Za-z0-9.:-]*")
USUAL_KEY = f"~/.ssh/{workshop.BASE}-link"
MAIN_ONLY = ("start", "answer", "approve", "reject", "show-first", "request", "note", "next", "close", "connect")


def require_main(cmd: str, state: Path) -> None:
    """On a helper the person's decisions have no place: the questions and the queue are on the main computer. A lead still starts its workers."""
    if cmd in MAIN_ONLY and not os.environ.get("UML_ROLE") and (me := machines.helper(state)):
        raise core.DispatchError(f"this computer is the helper \"{me['name']}\": the dispatcher is on {', '.join(me['to'])}, do it there. The main computer is out of use — `dispatch machines leave`")


def quoted(path) -> str:
    return "'" + str(path) + "'"


def entry(paths, name: str, key: str) -> str:
    """The line for authorized_keys: this key opens no shell and no tunnel, only the connection of this helper."""
    python = shutil.which("python3") or sys.executable
    command = f"{quoted(python)} -B {quoted(Path(paths.hub) / 'tools/dispatch/link.py')} {name}"
    if any(c in command for c in "\"\\\n"):
        raise core.DispatchError(f"the path of the workshop cannot stand in authorized_keys: {paths.hub}")
    return f'restrict,command="{command}" {key}'


def add(paths, name: str, key_file: str | None) -> list[str]:
    if not machines.NAME.fullmatch(name) or name in (machines.HERE, "hub"):
        raise core.DispatchError(f"a name of a computer: small Latin letters, digits and \"-\", up to 31, not \"{machines.HERE}\"")
    if machines.helper(paths.state):
        raise core.DispatchError("this computer is a helper itself; helpers are added on the main one")
    if not key_file:
        raise core.DispatchError(f"--key <file>: the public key made on the helper (`ssh-keygen -t ed25519 -f {USUAL_KEY}` there; the file ending in .pub is brought here)")
    try:
        found = KEY.fullmatch(Path(key_file).expanduser().read_text(encoding="utf-8").strip())
    except (OSError, UnicodeDecodeError) as e:
        raise core.DispatchError(f"the key is not read: {e}")
    if not found:
        raise core.DispatchError(f"{key_file} is not one public ssh key: it is one line beginning with ssh-ed25519, the file ending in .pub")
    paths.ensure()
    core.write_json(machines.folder(paths.state) / name / "known.json", {"added": core.now_iso(), "key": f"{found[1]} {found[2]}"})
    return [f"{name} is added. Now the person lets it in: this one line goes to the end of ~/.ssh/authorized_keys on this computer (the key opens nothing but this connection):", "",
            entry(paths, name, f"{found[1]} {found[2]}"), "",
            "Remote Login must be on here: System Settings → General → Sharing → Remote Login, only for this user.",
            f"Then on {name}: `dispatch machines join --name {name} --to <user>@<address of this computer>`"]


def live_there(paths, name: str) -> list[str]:
    return [r["run_id"] for r in core.load_runs(paths) if r.get("machine") == name and r.get("state") in core.ACTIVE_RUN_STATES]


def remove(paths, name: str, force: bool) -> list[str]:
    if name not in machines.names(paths.state):
        raise core.DispatchError(f"no computer {name}")
    if (live := live_there(paths, name)) and not force:
        raise core.DispatchError(f"{', '.join(live)} is on {name}: finish or stop them first. That computer is gone for good — `--force`: here they are marked stopped, there nothing changes")
    core.sync_asks(paths)
    for rid in live:
        with core.edit_run(paths, rid) as run:
            run.update(state="stopped", stopped=core.now_iso())
    theirs = {r["run_id"] for r in core.load_runs(paths) if r.get("machine") == name}
    with core.file_lock(paths.state / "asks.lock"):  # nobody there can hear an answer any more
        data = core.load_asks(paths)
        for it in data["items"]:
            if it["run"] in theirs and it["status"] == "open":
                it.update(status="answered", answer=f"computer {name} is removed", delivered=False, closed=core.now_iso(), settled={"why": "its computer is removed", "at": core.now_iso()})
        core.write_json(paths.asks, data)
    shutil.rmtree(machines.folder(paths.state) / name)
    return [f"{name} is removed, it is let in no more. Its line in ~/.ssh/authorized_keys can be deleted by the person."]


def join(paths, name: str | None, to: list[str], key: str | None, sh=None) -> list[str]:
    import assist
    if not name or not machines.NAME.fullmatch(name) or not to:
        raise core.DispatchError("join: --name <the name given on the main computer> --to <user>@<address>, --to again for a second address of the same computer")
    if wrong := [x for x in to if not TO.fullmatch(x)]:
        raise core.DispatchError(f"--to {wrong[0]}: <user>@<address>")
    if machines.names(paths.state):
        raise core.DispatchError(f"this computer is the main one for {', '.join(machines.names(paths.state))}: `dispatch machines remove` first")
    key = key or USUAL_KEY
    if not Path(key).expanduser().is_file():
        raise core.DispatchError(f"no key {key}: the person makes it, `ssh-keygen -t ed25519 -f {USUAL_KEY}`")
    old = machines.helper(paths.state)
    live = [r["run_id"] for r in core.load_runs(paths) if r.get("state") in core.ACTIVE_RUN_STATES and core.run_live(paths, r, core.snapshot(sh or core.Shell()))]
    if live and not old:
        raise core.DispatchError(f"agents of this computer's own dispatcher are not finished: {', '.join(live)}. Finish or stop them, then join: the main computer does not know them")
    import starts
    if starts.waits(paths) and not old:
        raise core.DispatchError("starts wait in the queue here: `dispatch queue`, take them away first")
    paths.ensure()
    left = core.read_json(paths.state / "helper-left.json", None) or {}
    since = (old or (left if left.get("name") == name else {})).get("since") or time.time()
    core.write_json(paths.state / "helper.json", {"name": name, "to": list(dict.fromkeys(to)), "key": key, "since": since, "joined": core.now_iso()})
    paths.dispatcher.unlink(missing_ok=True)  # its watcher leaves within a second
    assist.ensure(paths)
    return [f"This computer is now the helper \"{name}\". The dispatcher's chat here is released; the one on the main computer is the only one.",
            "In half a minute look at `dispatch machines` here and there: \"connected\" must stand in both."]


def leave(paths) -> list[str]:
    import assist
    me = machines.helper(paths.state)
    if not me:
        raise core.DispatchError("this computer is not a helper")
    (paths.state / "helper.json").replace(paths.state / "helper-left.json")
    errands.give_up(paths)
    autostart.remove(paths, running=lambda: assist.running(paths.state))
    live = [r["run_id"] for r in core.load_runs(paths) if r.get("state") in core.ACTIVE_RUN_STATES]
    return ["This computer is on its own again. Appoint its dispatcher as before; first make sure that the other computer is switched off or has `dispatch off`: two dispatchers would do the same work twice.",
            *([f"Agents that go on here and are yours now: {', '.join(live)}"] if live else [])]


def update(paths, name: str | None) -> list[str]:
    """Tell the helpers to update the plugin. Nothing goes with the order: from where, they know themselves."""
    if machines.helper(paths.state):
        raise core.DispatchError("this order is given on the main computer; this one updates by itself when the main one is newer")
    if not (names := [name] if name else machines.names(paths.state)):
        raise core.DispatchError("no second computer")
    if name and name not in machines.names(paths.state):
        raise core.DispatchError(f"no computer {name}")
    return [f"{n}: {orders.do(paths, n, 'update', {})}" for n in names]


def show(paths) -> list[str]:
    import assist
    assist.ensure(paths)
    rows = machines.lines(paths)
    return rows or ["This computer works alone. A second one that takes agents when this one is busy — tools/dispatch/MACHINES.md"]


def command(paths, a) -> list[str]:
    if os.environ.get("UML_ROLE") and a.what not in ("show", "check"):  # those only look
        raise core.DispatchError("machines: the person and the dispatcher decide which computers work together")
    if a.what == "check":
        import moving
        return moving.report(paths)
    if a.what in ("add", "remove") and not a.name:
        raise core.DispatchError(f"machines {a.what}: --name <name>")
    return {"show": lambda: show(paths), "add": lambda: add(paths, a.name, a.key), "remove": lambda: remove(paths, a.name, a.force), "join": lambda: join(paths, a.name, a.to, a.key), "update": lambda: update(paths, a.name),
            "leave": lambda: leave(paths)}[a.what]()
