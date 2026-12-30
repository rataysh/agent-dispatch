#!/usr/bin/env python3
"""The main computer's end of the connection with a helper: `link.py <name>`, the only command the helper's key may run (`dispatch machines add` prints the line for it).

A line of JSON from the helper, a line back, while the connection lives. From the helper: its state and the results of orders; back: new orders and which results are heard.
It writes only into the state folder: what comes over ssh has no keychain and may not open Documents, so everything else is left to the dispatcher (machines.bring_home).
The other end is not believed: it writes about its own runs only, under names checked here, and none of its words becomes a path.
"""
from __future__ import annotations

import contextlib
import json
import math
import os
import re
import secrets
import select
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import machines  # noqa: E402
import orders  # noqa: E402
import redact  # noqa: E402
import silence  # noqa: E402

LONGEST = 64_000_000  # bytes of one line
SILENT = 90.0  # the other end is gone without a word
TEXTS = ("status", "reports", "briefs", "plans", "validation")  # `<folder>/<run>.md`
PROBLEM = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.md")
OURS = ("matters", "brought", "bringing")  # fields the main computer adds to a run of the helper
SHAPES = {str: ("started", "terminal", "pane", "repo_copy", "cwd", "where", "agent", "model", "effort", "scope", "scope_outside", "outside", "merged", "merged_at", "stopped", "cleaned", "report", "parent", "done", "show_first", "error", "new_checks"),
          list: ("scope_paths", "approvals", "published"), dict: ("repo", "rejected", "new_in", "not_secret")}  # one field of another kind would stop every command that reads the runs
HERE_ONLY = ("plain", "disposable", "found")  # of an ordinary folder: such work never goes to a helper


class Wrong(Exception):
    """The other end says something it may not."""


def text_file(path: Path, text: str, at: float) -> None:
    """With the time it has there: by it the watcher tells a fresh status from an old one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(6)}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.utime(tmp, (at, at))
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def is_its(paths, name: str, run_id) -> bool:
    with contextlib.suppress(core.DispatchError):
        return (core.read_json(paths.runs / f"{core.run_name(run_id)}.json", None) or {}).get("machine") == name
    return False


def take_run(paths, name: str, run: dict) -> None:
    rid = core.run_name(run.get("run_id"))
    have = core.read_json(paths.runs / f"{rid}.json", None)
    if have is not None and have.get("machine") != name:
        raise Wrong(f"run {rid} is not of {name}")
    if not all(isinstance(run.get(k), str) for k in ("project", "title", "role", "state", "worktree", "branch")):
        raise Wrong(f"run {rid}: the record is damaged")
    if bad := [k for kind, keys in SHAPES.items() for k in keys if run.get(k) is not None and not isinstance(run[k], kind)]:
        raise Wrong(f"run {rid}: damaged fields: {', '.join(bad)}")
    if not core.stamp(run.get("started")) or not all(isinstance(x, str) for x in run.get("scope_paths") or []) or not all(isinstance(x, dict) for x in run.get("approvals") or []):
        raise Wrong(f"run {rid}: the record is damaged")
    run = {**{k: v for k, v in run.items() if k not in (*OURS, *HERE_ONLY)}, "machine": name, "main_copy": False, "status_file": str(paths.status / f"{rid}.md"), "brief": str(paths.briefs / f"{rid}.md"),
           **({"report": str(paths.state / "reports" / f"{rid}.md")} if run.get("report") else {})}
    with core.file_lock(paths.state / "locks" / f"{rid}.lock", wait=core.RUN_LOCK_WAIT):
        have = core.read_json(paths.runs / f"{rid}.json", None) or {}
        new = {**run, **{k: have[k] for k in OURS if k in have}}
        if new != have:
            core.save_run(paths, new)


def take_text(paths, name: str, key: str, it: dict) -> None:
    kind, _, file = str(key).partition("/")
    text, at = it.get("text"), it.get("at")
    if not isinstance(text, str) or not isinstance(at, (int, float)):
        raise Wrong(f"{key[:80]}: damaged")
    if kind in TEXTS and file.endswith(".md") and is_its(paths, name, file[:-3]):
        text_file(paths.state / kind / file, text, at)
    elif kind == "problems" and PROBLEM.fullmatch(file):  # the same name may be another record here
        text_file(paths.state / kind / f"{file[:-3]}-{name}.md", text, at)
    else:
        raise Wrong(f"{key[:80]!r} is not a file of {name}")


def number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def take_snap(where: Path, name: str, runs: list[dict], snap: dict) -> None:
    """Terminals and agents of its own runs only: under the name of ours it would speak for them."""
    def of(key: str) -> set:
        return {r.get(key) for r in runs if r.get("machine") == name} - {r.get(key) for r in runs if r.get("machine") != name} - {None}
    terminals = {h: t for h, t in (snap.get("terminals") or {}).items() if isinstance(t, dict) and h in of("terminal")}
    agents = [a for a in snap.get("agents") or [] if isinstance(a, dict) and isinstance(a.get("paneKey"), str) and a["paneKey"] in of("pane") and number(a.get("updatedAt") or 0)
              and all(a.get(k) is None or isinstance(a[k], str) for k in ("state", "lastAssistantMessage"))]
    screens = {r: {"status": s.get("status"), "tail": redact.screen([x for x in s["tail"] if isinstance(x, str)])} for r, s in (snap.get("screens") or {}).items() if isinstance(s, dict) and isinstance(s.get("tail"), list)}
    core.write_json(where / "snap.json", {"terminals": terminals, "agents": agents, "screens": screens})


def answered(paths, name: str, runs: list[dict]) -> list[dict]:
    """Questions of its runs that are answered here: until it knows that, it keeps the copy of a finished run."""
    its = {r["run_id"] for r in runs if r.get("machine") == name and not r.get("cleaned")}
    return [{"run": it["run"], "raw": it["raw"]} for it in (core.load_asks(paths)["items"] if its else []) if it["run"] in its and it["status"] == "answered" and not it.get("cleared")]


def known(can) -> dict:
    """What it says it can do, in the shape machines.refusal reads."""
    can = can if isinstance(can, dict) else {}
    kinds = {k: {"go": can[k].get("go") is True, "line": core.clip(can[k].get("line"), 200)} for k in ("agent", "heavy") if isinstance(can.get(k), dict)}
    listed = can.get("projects") if isinstance(can.get("projects"), dict) else {}
    return {**kinds, "holder": core.clip(can.get("holder"), 100), "programs": [p for p in can.get("programs") or [] if isinstance(p, str)] if isinstance(can.get("programs"), list) else [],
            "projects": {str(k): core.clip(v, 300) for k, v in listed.items()}}


def take(paths, name: str, said: dict, now: float) -> dict:
    """One word of the helper → the answer."""
    if said.get("v") != machines.PROTOCOL:
        raise Wrong(f"another version of the connection ({said.get('v')}, here {machines.PROTOCOL}): update the plugin on both computers")
    where, refused = machines.folder(paths.state) / name, []
    if said.get("bye") in silence.BYES:  # its last word: nothing is handed over any more
        core.write_json(where / "info.json", {**machines.info(paths.state, name), "seen": now, "bye": said["bye"]})
        return {"v": machines.PROTOCOL, "orders": []}

    def each(items, one) -> None:
        for item in items:
            try:
                one(item)
            except (Wrong, core.DispatchError, KeyError, TypeError, ValueError, OverflowError, AttributeError) as e:
                refused.append(core.clip(str(e), 200))
    each(said.get("runs") or [], lambda run: take_run(paths, name, run))
    each((said.get("texts") or {}).items(), lambda kv: take_text(paths, name, *kv))

    def sent(kv) -> None:
        if not is_its(paths, name, kv[0]):
            raise Wrong(f"{kv[0]!r} is not a run of {name}")
        if not number(kv[1]):
            raise Wrong(f"sent {kv[0]}: damaged")
        core.write_json(paths.sent / f"{kv[0]}.json", float(kv[1]))
    each((said.get("sent") or {}).items(), sent)
    runs = core.load_runs(paths)
    if said.get("snap") is not None:
        each([said["snap"]], lambda snap: take_snap(where, name, runs, snap))
    results = said.get("results") if isinstance(said.get("results"), dict) else {}
    for id_, result in results.items():  # last: whoever waits for it finds the run already here
        if re.fullmatch(r"[0-9]+-[0-9a-f]{12}", id_) and isinstance(result, dict):
            orders.finish(paths.state, name, id_, result)
    skew = now - said["at"] if number(said.get("at")) else 0
    core.write_json(where / "info.json", {"seen": now, "skew": round(skew, 1), "version": str(said.get("version") or ""), "kept": said["kept"] if isinstance(said.get("kept"), bool) else None, "renew": core.clip(said["renew"], 500) if isinstance(said.get("renew"), str) else "", "address": (os.environ.get("SSH_CONNECTION") or "").split(" ")[0], "can": known(said.get("can")), "stirred": {k: v for k, v in (said.get("stirred") if isinstance(said.get("stirred"), dict) else {}).items() if number(v)}, "refused": refused[:5]})
    return {"v": machines.PROTOCOL, "version": machines.version(paths), "heard": list(results), "orders": [] if core.is_off(paths) else orders.hand_over(paths.state, name, now), "answered": answered(paths, name, runs), "refused": refused[:5]}


def read_lines(stream, silent: float):
    """Lines as they come; ends when the other end is gone or says nothing for too long."""
    fd, buf = stream.fileno(), b""
    while select.select([fd], [], [], silent)[0]:
        chunk = os.read(fd, 1 << 20)
        if not chunk:
            return
        buf += chunk
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            yield line
        if len(buf) > LONGEST:
            return


def serve(paths, name: str, stream, out, silent: float = SILENT, wall=time.time) -> int:
    def say(data: dict) -> None:
        out.write(json.dumps(data, ensure_ascii=False) + "\n")
        out.flush()
    if not machines.NAME.fullmatch(name) or name not in machines.names(paths.state):
        say({"error": f"this computer does not know \"{core.clip(name, 40)}\": here `dispatch machines add <name>`"})
        return 1
    if machines.helper(paths.state):
        say({"error": "this computer is a helper itself: the main one is another"})
        return 1
    me, turn = secrets.token_hex(8), machines.folder(paths.state) / name / "turn"
    turn.write_text(me)  # the newest connection counts: the one before may hang half dead for a minute
    for line in read_lines(stream, silent):
        try:
            if turn.read_text() != me or name not in machines.names(paths.state):
                return 0
            said = json.loads(line)
            if not isinstance(said, dict):
                raise Wrong("not an object")
            say(take(paths, name, said, wall()))
        except (Wrong, ValueError, OSError, core.DispatchError) as e:
            say({"error": core.clip(str(e), 300)})
            return 1
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("link: only the helper's name; a person needs `dispatch machines`")
    with contextlib.suppress(BrokenPipeError, KeyboardInterrupt):
        sys.exit(serve(core.Paths(), sys.argv[1], sys.stdin, sys.stdout))
