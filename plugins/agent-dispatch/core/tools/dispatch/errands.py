"""Orders of the main computer on a helper: the list, what may begin beside what, and what each of them does (assist.py runs them, orders.py gives them).

An order's id makes it happen once: `<state>/assist/orders/<id>.json` is written before the work, the result after it; one that broke off in the middle is reported, never repeated.
"""
from __future__ import annotations

import contextlib
import os
import re
import subprocess
import tempfile
from pathlib import Path

import address
import dispatch_core as core
import machines
import orders as given

LATE = 120.0  # an order that reached us later than that is not begun: the dispatcher has long gone on
KEEP = 24 * 3600
ORDERS = ("start", "send", "consent", "approve", "show-first", "reject", "scope", "stop", "merge", "screen", "file", "update")
BIG = ("start", "merge")  # an update waits for them, and they for it
TOO_LATE = {"state": "done", "result": {"ok": False, "error": "the order came too late and was not begun"}}


def book(state: Path) -> Path:
    return Path(state) / "assist" / "orders"


def lane(o: dict) -> str:
    """One after another in a lane: two starts, two words to one agent. A merge has its own: its checks may take an hour."""
    return "start" if o["what"] == "start" else f"{'merge ' if o['what'] == 'merge' else ''}{(o.get('args') or {}).get('run')}"


def take_orders(paths, orders: list, now: float) -> None:
    for o in orders:
        if not (isinstance(o, dict) and re.fullmatch(r"[0-9]+-[0-9a-f]{12}", str(o.get("id"))) and isinstance(o.get("args"), dict)):
            continue
        path = book(paths.state) / f"{o['id']}.json"
        if path.exists():
            continue  # after a break it is handed over again
        new = {"id": o["id"], "what": o.get("what"), "args": o["args"], "state": "new", "at": now}
        if o.get("what") not in ORDERS:
            new.update(state="done", result={"ok": False, "error": f"this version does not know the order {core.clip(o.get('what'), 40)}: update the plugin here"})
        elif not isinstance(o.get("age"), (int, float)) or o["age"] > LATE:
            new.update(TOO_LATE)
        else:
            new["given"] = now - o["age"]
        core.write_json(path, new)


def ledger(state: Path) -> list[dict]:
    found = [core.read_json(p, None) for p in book(state).glob("*.json")]
    return sorted((o for o in found if isinstance(o, dict) and o.get("id")), key=lambda o: (o.get("at", 0), o["id"]))


def work_off(paths, own: dict, now: float, begin) -> None:
    """Begin what may begin and see what has ended. own — {id: process} of this process; after its restart an order is known by its pid."""
    import renew
    busy, all_, held = set(), ledger(paths.state), renew.under_way(paths.state)
    for o in all_:
        path = book(paths.state) / f"{o['id']}.json"
        if o["state"] == "begun":
            child = own.get(o["id"])
            if not child and o.get("pid"):
                with contextlib.suppress(OSError):
                    os.waitpid(o["pid"], os.WNOHANG)  # begun by this very process before it started itself again
            if child.poll() is None if child else core.pid_alive(o.get("pid")):
                busy.add(lane(o))
                continue
            own.pop(o["id"], None)
            if (core.read_json(path, None) or {}).get("state") == "begun":  # it writes the result before it ends
                core.write_json(path, {**o, "state": "done", "result": {"ok": False, "error": f"the order ({o['what']}) broke off in the middle, it may be half done: look at `dispatch status`"}})
        elif o["state"] == "heard" and now - o.get("at", 0) > KEEP:
            path.unlink(missing_ok=True)
    for o in all_:  # it has told its result and ended; kept here it would look like news at every moment, and the helper would never pause (assist.talk)
        if o["state"] not in ("new", "begun") and (child := own.get(o["id"])) and child.poll() is not None:
            del own[o["id"]]
    for o in all_:
        path = book(paths.state) / f"{o['id']}.json"
        if o["state"] == "new" and now - o.get("given", o.get("at", 0)) > given.WAIT.get(o["what"], given.USUAL):
            core.write_json(path, {**o, **TOO_LATE})  # it stood behind another one, or this computer slept: the main one has given it up
        elif o["state"] == "new" and lane(o) not in busy and not (held and o["what"] in BIG):
            busy.add(lane(o))
            core.write_json(path, {**o, "state": "begun", "pid": None})
            own[o["id"]] = begin(path)


def give_up(paths) -> None:
    """This computer helps no more: what has not begun does not begin."""
    for o in ledger(paths.state):
        if o["state"] == "new":
            core.write_json(book(paths.state) / f"{o['id']}.json", {**o, **TOO_LATE})


def take_answers(paths, said: list) -> None:
    """Questions answered on the main computer: without this a finished run here waits for the person for ever and its copy is not removed."""
    said = [x for x in said if isinstance(x, dict) and isinstance(x.get("run"), str) and isinstance(x.get("raw"), str)]
    if not said or all(any(it["run"] == x["run"] and it["raw"] == x["raw"] and it["status"] == "answered" for it in core.load_asks(paths)["items"]) for x in said):
        return
    with core.file_lock(paths.state / "asks.lock", wait=5):
        data = core.load_asks(paths)
        for x in said:
            it = next((it for it in reversed(data["items"]) if it["run"] == x["run"] and it["raw"] == x["raw"]), None)
            if it is None:
                kind, what, go = core.split_ask(x["raw"])
                it = {"n": data["next"], "run": x["run"], "project": (core.read_json(paths.runs / f"{core.run_name(x['run'])}.json", None) or {}).get("project"), "kind": kind, "what": what, "go": go, "raw": x["raw"], "opened": core.now_iso()}
                data["next"] += 1
                data["items"].append(it)
            if it.get("status") != "answered":
                it.update(status="answered", answer="on the main computer", delivered=True, closed=core.now_iso())
        core.write_json(paths.asks, data)


def fresh_rules(paths) -> None:
    """The person's folder (projects, rules, cards) comes from git, if it is there: the main computer has just changed it. Only forward; what is in the way stays."""
    home = (core.engine.info(paths.hub) or {}).get("home")
    if home and (Path(home) / ".git").exists():
        subprocess.run(["git", "-C", home, "pull", "-q", "--ff-only"], capture_output=True, timeout=60, stdin=subprocess.DEVNULL, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})


def carry_out(sh, paths, what: str, a: dict):
    """The same functions as on one computer: every refusal of theirs stays in force."""
    if what == "start":
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            fresh_rules(paths)
        core.engine.before("start")
        with tempfile.NamedTemporaryFile("w", suffix=".md", encoding="utf-8") as f:
            f.write(a["task"])
            f.flush()
            more = {k: a.get(k) for k in ("agent", "model", "effort", "show_first", "add", "only_read", "new_project") if a.get(k)}
            return core.cmd_start(sh, paths, a["project"], a["title"], f.name, a["role"], "main", a.get("scope"), a.get("done"), a.get("outside"), **more)["run_id"]
    if what == "update":
        import renew
        return renew.ask(paths, a)
    run = core.load_run(paths, a["run"])
    if run.get("machine"):
        raise core.DispatchError(f"{a['run']} is not a run of this computer")
    if what == "send":
        return core.cmd_send(sh, paths, a["run"], a["text"])
    if what == "consent":
        return core.record_approval(paths, a["ask"], a["text"])
    if what == "approve":
        core.engine.before("approve")
        return core.cmd_approve(paths, a["run"], a["kind"], a["words"], a.get("to"))
    if what == "show-first":
        return core.cmd_show_first(paths, a["run"], a["words"])
    if what == "reject":
        core.cmd_reject(paths, a["run"], a["words"])
        return None
    if what == "scope":
        import reach
        return reach.widen(sh, paths, a["run"], a["add"], a["why"])
    if what == "stop":
        return core.cmd_stop(sh, paths, a["run"])
    if what == "screen":
        return {k: v for k, v in core.screen(sh, paths, run).items() if k in ("status", "tail")}
    if what == "file":
        import look
        return look.read(run, a["path"])
    if what == "merge":
        core.engine.before("merge")
        return core.cmd_merge(sh, paths, a["run"], a.get("no_checks") is True, approved=a.get("approved"), outside=a.get("outside"), new_checks=a.get("new_checks"), not_secret=a.get("not_secret"))
    raise core.DispatchError(f"no order {what}")


def do(paths, path: Path, sh=None) -> int:
    o = core.read_json(path, None)
    core.write_json(path, {**o, "pid": os.getpid()})
    try:
        core.require_on(paths)
        result = {"ok": True, "value": carry_out(sh or core.Shell(), paths, o["what"], o["args"])}
    except core.NotNow as e:
        result = {"ok": False, "later": True, "error": str(e)}
    except Exception as e:  # noqa: BLE001 — whatever it is, the dispatcher must hear it
        result = {"ok": False, "error": address.hide(str(e)) if isinstance(e, core.DispatchError) else f"{type(e).__name__}: {core.clip(str(e), 400)}"}
    core.write_json(path, {**o, "state": "done", "result": result})
    return 0
