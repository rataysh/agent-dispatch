"""Two computers and one dispatcher. The main one has the dispatcher's chat, the questions, the page and the queue; a helper only runs agents for it.

Each computer has the whole tool and a state folder of its own: locks, terminals and processes belong to one computer, so the folder is never shared. The
helper itself connects to the main one (assist.py) and keeps the connection: it hands over its runs and takes orders (orders.py), the main one answers
(link.py). That way the helper's agents start from the person's own session there, where the keychain is open, and a laptop needs no door to it.

On the main one `<state>/machines/<name>/`: `known.json` — added by the person, `info.json` — what the helper said last, `snap.json` — its terminals,
`orders/`. Its runs lie in `runs/` as our own with `machine: <name>`. On a helper: `<state>/helper.json`.
"""
from __future__ import annotations

import datetime as dt
import re
import time
from pathlib import Path

import dispatch_core as core
import silence

PROTOCOL = 1
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,30}")
HERE = "here"
QUIET = 30.0  # seconds without a word: no new orders go there
GONE = 180.0  # the dispatcher is told, once
AGAIN = 600.0  # the server did not answer: the next try to bring merged work into the person's folder
SKEW = 60.0  # clocks apart by more than this: times on the page would lie


def folder(state: Path) -> Path:
    return Path(state) / "machines"


def names(state: Path) -> list[str]:
    return sorted(p.parent.name for p in folder(state).glob("*/known.json") if NAME.fullmatch(p.parent.name))


def info(state: Path, name: str) -> dict:
    data = core.read_json(folder(state) / name / "info.json", None)
    return data if isinstance(data, dict) else {}


def seen(state: Path, name: str) -> float:
    at = info(state, name).get("seen")
    return float(at) if isinstance(at, (int, float)) else 0.0


def connected(state: Path, name: str, now: float | None = None) -> bool:
    return (time.time() if now is None else now) - seen(state, name) < QUIET and not info(state, name).get("bye")


def away(state: Path, run: dict, now: float | None = None) -> bool:
    """The run is on a helper that does not answer: what we know of it is old."""
    return bool(run.get("machine")) and not connected(state, run["machine"], now)


def removed(state: Path, run: dict) -> bool:
    """Its computer does not belong to us any more: what is written about the run is written here."""
    return bool(run.get("machine")) and run["machine"] not in names(state)


def helper(state: Path) -> dict | None:
    """This computer helps another one; None — it is on its own or the main one."""
    data = core.read_json(Path(state) / "helper.json", None)
    return data if isinstance(data, dict) and isinstance(data.get("name"), str) else None


def why_no_dispatcher(state: Path) -> str:
    """'' — a chat here may be the dispatcher."""
    if not (me := helper(state)):
        return ""
    return (f"This chat is NOT the dispatcher: this computer (\"{me['name']}\") helps the main one, {', '.join(me.get('to') or [])}, and the dispatcher's chat is there. "
            "Tell the person: open that chat from here in the Claude app or on claude.ai/code (Remote Control). If the main computer is out of use: `dispatch machines leave` makes this one independent again.")


# ---------------------------------------------------------------- what the rest of the code sees


def with_far(state: Path, snap: dict) -> dict:
    """The terminals of the helpers beside our own, as they were at the last word."""
    ours = {t.get("paneKey") for t in snap["terminals"].values()}
    for name in names(state):
        far = core.read_json(folder(state) / name / "snap.json", None)
        if isinstance(far, dict) and isinstance(far.get("terminals"), dict) and isinstance(far.get("agents"), list):
            snap = {"terminals": {**far["terminals"], **snap["terminals"]}, "agents": [*snap["agents"], *(a for a in far["agents"] if isinstance(a, dict) and a.get("paneKey") not in ours)]}
    return snap


def screen(state: Path, run: dict) -> dict:
    """The last screen of an agent that waits there, in the form of `terminal read`."""
    far = core.read_json(folder(state) / run["machine"] / "snap.json", None)
    found = (far.get("screens") or {}).get(run["run_id"]) if isinstance(far, dict) else None
    return found if isinstance(found, dict) else {}


def stirred(state: Path, run: dict) -> float:
    """When a file of its copy changed, by the word of the helper (waits.touched looks only at this disk)."""
    at = (info(state, run["machine"]).get("stirred") or {}).get(run["run_id"])
    return float(at) if isinstance(at, (int, float)) else 0.0


def hour(at: float) -> str:
    then = dt.datetime.fromtimestamp(at)
    return f"{then:%H:%M}" if then.date() == dt.date.today() else f"{then:%d.%m %H:%M}"


def note(state: Path, run: dict) -> str:
    """For a line of `status`: where it runs."""
    if not run.get("machine"):
        return ""
    return f" · on {run['machine']}" + (f", which has been silent since {hour(at) if (at := seen(state, run['machine'])) else 'the start'}: this may be old" if away(state, run) else "")


def lines(paths, now: float | None = None) -> list[str]:
    now, out = time.time() if now is None else now, []
    if helper(paths.state):
        import assist
        return [assist.line(paths)]
    for name in names(paths.state):
        it = info(paths.state, name)
        if not it:
            out.append(f"Computer {name}: added, has not connected yet: there — `dispatch machines join`")
        elif not connected(paths.state, name, now):
            out.append(f"Computer {name}: silent since {hour(seen(paths.state, name))}: {silence.why(it)}")
        else:
            can = it.get("can") or {}
            skew = it.get("skew") or 0
            out.append(f"Computer {name}: connected · a new agent {(can.get('agent') or {}).get('line') or 'not known'}" + (f" · heavy work now: {can['holder']}" if can.get("holder") else "")
                       + versions(it, version(paths))
                       + (f" · its clock is {abs(skew):.0f} s apart from ours: switch on the automatic time" if abs(skew) > SKEW else ""))
    return out


def versions(it: dict, here: str) -> str:
    """Both, always: whoever looks here wants to know whether the update has come."""
    import renew
    there, said = it.get("version") or "", it.get("renew") or ""
    if not (there or here):
        return ""
    out_ = f" · version {there or 'not known'}, here {here or 'a workshop of its own'}"
    if renew.newer(here, there):
        out_ += "" if said else ": it takes the new one by itself" if it.get("kept") is not None else ": too old to update by itself, the last time by hand there"
    elif renew.newer(there, here):
        out_ += ": update this one"
    return out_ + (f" · {said}" if said else "") + (" · after a restart it does NOT start by itself: there `dispatch machines`" if it.get("kept") is False else "")


def version(paths) -> str:
    import engine
    return str((engine.info(paths.hub) or {}).get("version") or "")


def events(paths, seen_: dict, now: float) -> list[str]:
    """A helper with work on it that has gone silent, once until it is back."""
    told, out = seen_.setdefault("machines", []), []
    live = [r for r in core.load_runs(paths) if r.get("machine") and r.get("state") in core.ACTIVE_RUN_STATES]
    for name in names(paths.state):
        if connected(paths.state, name, now):
            told[:] = [x for x in told if x != name]
        elif name not in told and now - seen(paths.state, name) > GONE and (there := [r["run_id"] for r in live if r["machine"] == name]):
            told.append(name)
            out.append(f"computer {name} has been silent since {hour(seen(paths.state, name))}, with {', '.join(there)} on it: they go on or sleep with it, nothing reaches them until it is back. "
                       f"Tell the person in one line: {silence.why(info(paths.state, name))}")
    return out


def bring_home(sh, paths, now: float | None = None) -> list[str]:
    """Merged there: the person's folder on this computer is brought up to date too, as after a merge here. Not by link.py: what comes over ssh may not open Documents."""
    out, now = [], time.time() if now is None else now
    for run in core.load_runs(paths):
        what, tried = str(run.get("merged")), run.get("bringing") or {}  # a run may merge again
        if not run.get("machine") or run.get("state") != "merged" or run.get("brought") == what or run.get("guest") or not run.get("repo"):
            continue
        again = tried.get("what") == what
        if again and now - tried.get("at", 0) < AGAIN:
            continue
        came = True
        try:
            home, said = core.repos.home(paths.hub, run["project"]), ""
            if home and home.clone.is_dir():
                code, _, err = sh.git(home.clone, "fetch", "origin", home.main, timeout=60)
                came = code == 0
                said = core.update_local_main(sh, home.clone, home.main) if came else f"the person's folder {home.clone} is NOT updated yet, it is tried again by itself: git fetch: {core.clip(err, 200)}"
        except (core.repos.Broken, core.DispatchError) as e:
            said = str(e)
        with core.edit_run(paths, run["run_id"]) as saved:
            saved.update({"brought": what} if came else {"bringing": {"what": what, "at": now}})
        if said and (came or not again):
            out.append(f"{run['run_id']} ({run['project']}), merged on {run['machine']}: {said}")
    return out


# ---------------------------------------------------------------- where a start goes


def refusal(paths, name: str, want: dict, now: float | None = None) -> tuple[str, bool]:
    """('', …) — the helper takes this start now; otherwise why not, and whether waiting helps: only when it is busy or hot, or its heavy place is taken.
    want: {project, role, base, agent, heavy, by_agent}."""
    if name not in names(paths.state):
        return f"no computer {name}: " + (", ".join(names(paths.state)) or "none is added, `dispatch machines add <name>`"), False
    if want.get("by_agent"):
        return "an agent's helpers work on its own computer: its branch is only there", False
    if want["role"] == "worker" or want["base"] != "main":
        return "a worker and a start from another branch stay on this computer: that branch is not on the server", False
    try:
        home = core.repos.home(paths.hub, want["project"])
    except core.repos.Broken as e:
        return str(e), False
    if not home:
        return f"{want['project']} is an ordinary folder of this computer or a project of the workshop: only one with a repository on a server can go to another computer", False
    can = info(paths.state, name).get("can") or {}
    if not connected(paths.state, name, now):
        return f"{name} is not connected" + (f" since {hour(at)}" if (at := seen(paths.state, name)) else " yet"), False
    if why := (can.get("projects") or {}).get(want["project"], "it does not know this project: its list of projects is older than ours"):
        return f"{want['project']} on {name}: {why}", False
    if want["agent"] not in (can.get("programs") or []):
        return f"{name} has no program {want['agent']}", False
    for kind in ("agent", *(("heavy",) if want.get("heavy") else ())):
        if not (can.get(kind) or {}).get("go"):
            return f"{name}: {(can.get(kind) or {}).get('line') or 'busy'}", True
    if want.get("heavy") and can.get("holder"):
        return f"{name}: heavy work runs already: {can['holder']}", True
    return "", True


def wanted(argv: list[str], by_agent: bool) -> dict:
    """The same facts from the command line of a queued start."""
    def after(flag: str, usual: str = "") -> str:
        for at, x in enumerate(argv):
            if x == flag and at + 1 < len(argv):
                return argv[at + 1]
            if x.startswith(flag + "="):
                return x.partition("=")[2]
        return usual
    return {"project": after("--project"), "role": after("--role", "lead"), "base": after("--base", "main"), "agent": after("--agent", "claude"), "heavy": "--heavy" in argv, "on": after("--on"), "by_agent": by_agent}


def choose(paths, want: dict, on: str | None, here: bool, now: float | None = None) -> str | None:
    """The helper this start goes to now; None — it stays here, to start or to wait. here — may it start on this computer: without --on ours is first."""
    if on == HERE:
        return None
    if on:
        why, waits = refusal(paths, on, want, now)
        if why:
            raise core.NotNow(why) if waits else core.DispatchError(f"--on {on}: {why}")
        return on
    return None if here else next((name for name in names(paths.state) if not refusal(paths, name, want, now)[0]), None)


def heavy_here(state: Path) -> bool:
    """The one heavy place of this computer is free."""
    import heavy
    return not heavy.holder(state) and not heavy.waiting(state)


def may_begin(paths, it: dict, here: bool) -> bool:
    """For the queue: is there a computer for this start now."""
    want = wanted(it["argv"], bool(it["env"].get("UML_ROLE")))
    try:
        return bool(choose(paths, want, want["on"] or None, here)) or (here and want["on"] in ("", HERE))
    except core.NotNow:
        return False
    except core.DispatchError:
        return True  # it will never begin: let it fail aloud, with this reason
