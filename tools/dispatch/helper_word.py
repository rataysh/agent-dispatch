"""What a helper tells the main computer: its runs and their files, its terminals, whether it can take more (assist.py sends it, link.py reads it).

Only runs started since this computer became a helper: older ones are its own business. A file is sent when it has changed.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import time

import autostart
import dispatch_core as core
import link
import machines
import renew

LOOK = 15.0  # seconds: how often this computer looks at itself, its load, heat and projects
STIRRED = 300.0


def note(path, **kv) -> None:
    """The state of the connection for `dispatch status` here. Written when it says something new; the time alone — before it looks like a lost connection."""
    was = core.read_json(path, None) or {}
    new = {**was, **kv, "pid": os.getpid()}
    if {**new, "heard": 0} != {**was, "heard": 0} or abs((new.get("heard") or 0) - (was.get("heard") or 0)) >= machines.QUIET / 2:
        core.write_json(path, new)


class Word:
    """What the main computer does not know yet. A new connection begins from nothing: it is told everything again."""

    def __init__(self, sh, paths, me: dict, access=None):
        self.sh, self.paths, self.me = sh, paths, me
        self.told: dict[str, object] = {}
        self.can, self.looked, self.stirred, self.walked = {}, 0.0, {}, 0.0
        self.live, self.working = False, []
        self.access = access

    def runs(self) -> list[dict]:
        """Those started since this computer became a helper: older ones are its own business."""
        return [r for r in core.load_runs(self.paths) if not r.get("machine") and not r.get("plain") and core.stamp(r.get("started")) >= self.me["since"]]

    def look(self, now: float) -> None:
        import heat
        import heavy
        import machine
        if now - self.looked < LOOK:
            return
        self.looked = now
        heat.look(self.paths.state, now)
        held = heavy.holder(self.paths.state)
        self.can = {**{kind: {"go": (a := machine.ask(self.paths.state, kind, 0, now)).go, "line": a.line() or "can start"} for kind in ("agent", "heavy")},
                    "holder": (held["what"] if held else "") or (heavy.waiting(self.paths.state) or [{"what": ""}])[0]["what"],
                    "programs": [p for p, name in (("claude", "claude"), ("codex", "codex"), ("antigravity", "agy")) if shutil.which(name)], "projects": projects(self.paths, self.access)}

    def say(self, now: float) -> tuple[dict, dict]:
        """(the word, what counts as told once it is answered)"""
        self.look(now)
        runs, told = self.runs(), dict(self.told)

        def new(key: str, mark) -> bool:
            if told.get(key) == mark:
                return False
            told[key] = mark
            return True
        active = [r for r in runs if core.run_live(self.paths, r, None)]
        self.live, self.working = bool(active), None if active else []
        word = {"v": machines.PROTOCOL, "at": now, "version": machines.version(self.paths), "kept": autostart.installed(self.paths), "renew": renew.text(self.paths), "can": self.can, "texts": {}, "sent": {},
                "runs": [r for r in runs if new(f"run {r['run_id']}", hashlib.sha256(json.dumps(r, sort_keys=True).encode()).hexdigest())]}
        files = [(f"{kind}/{r['run_id']}.md", self.paths.state / kind / f"{r['run_id']}.md") for r in runs for kind in link.TEXTS]
        files += [(f"problems/{p.name}", p) for p in (self.paths.state / "problems").glob("*.md") if link.PROBLEM.fullmatch(p.name)]
        for key, path in files:
            with contextlib.suppress(OSError):
                st = path.stat()
                if (not key.startswith("problems/") or st.st_mtime >= self.me["since"]) and new(key, (st.st_mtime_ns, st.st_size)):
                    word["texts"][key] = {"text": path.read_text(encoding="utf-8", errors="replace"), "at": st.st_mtime}
        for r in runs:
            at = core.read_json(self.paths.sent / f"{r['run_id']}.json", 0)
            if at and new(f"sent {r['run_id']}", at):
                word["sent"][r["run_id"]] = at
        with contextlib.suppress(core.DispatchError):  # the terminals do not answer: the last picture stays
            word["snap"] = self.snap(active, runs)
        if active and now - self.walked > STIRRED:
            import waits
            self.stirred = {r["run_id"]: at for r in active if (at := waits.touched(r.get("worktree"), now - STIRRED))}
            self.walked = now
        word["stirred"] = self.stirred
        return word, told

    def snap(self, active: list[dict], runs: list[dict]) -> dict:
        if not any(r.get("terminal") for r in runs):
            self.working = []
            return {"terminals": {}, "agents": [], "screens": {}}
        ours, snap = {r.get("terminal") for r in runs}, core.snapshot(self.sh)
        self.working = [r["run_id"] for r in active if at_work(self.paths, r, snap)]
        terminals = {h: t for h, t in snap["terminals"].items() if h in ours}
        panes = {t.get("paneKey") for t in terminals.values()} | {r.get("pane") for r in runs}
        screens = {}
        for r in active:
            state = core.agent_state(r, snap)[0]
            if state in ("waiting", "blocked", "started") or core.ended(r, snap):
                with contextlib.suppress(core.DispatchError):
                    term = core.screen(self.sh, self.paths, r)
                    screens[r["run_id"]] = {"status": term.get("status"), "tail": term.get("tail") or []}
        return {"terminals": terminals, "agents": [a for a in snap["agents"] if a.get("paneKey") in panes], "screens": screens}


def at_work(paths, run: dict, snap: dict) -> bool:
    """An update waits for it. One that stands at a question, or whose program reports nothing, would hold it for days."""
    state = core.settled_state(paths, run, snap)[0]
    return state == "working" or state == "started" and time.time() - core.stamp(run.get("started")) < renew.YOUNG


def projects(paths, access=None) -> dict:
    """{name: '' — a start is possible, or what is missing}"""
    try:
        table = core.repos.table(paths.hub)
    except core.repos.Broken:
        return {}
    out = {}
    for name, home in table.items():
        if access and (why := access.why(home.clone)):
            out[name] = why
            continue
        try:
            core.repos.require_ready(home)
            out[name] = ""
        except core.repos.Broken as e:
            out[name] = core.clip(str(e), 300)
    return out
