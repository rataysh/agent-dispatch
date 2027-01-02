"""What agents leave behind in the state folder: a working folder of each task that goes with its copy, and a line about the big things nobody deletes.

Agents put renders and probes into folders they named themselves, and no code knew whose they were. What is there already
is only named, with its size: deleting it is the person's word.
"""
from __future__ import annotations

import time
from pathlib import Path

import dispatch_core as core
import plain

WORK = "work"
DAY = 86400
LARGE_KB = 50_000
OURS = {"briefs", "core", "assist", "heat", "heavy", "locks", "machines", "page", "pages", "plans", "problems", "queue", "reports", "runs", "sent", "settings",
        "snapshots", "status", "terms", "turns", "validation", WORK}  # the tool made them and keeps them in order; `files`, `kept` and `artifacts` are only filled


def folder(state: Path, run: dict) -> Path:
    return state / WORK / run["run_id"]


def for_brief(state: Path, run: dict) -> str:
    """Only for whoever can write there and has a copy that will be removed."""
    if run["role"] == "research" or run.get("main_copy") or run.get("agent", "claude") != "claude":
        return ""
    return (f"- Working files (renders, downloads, probes, scripts of one day): `{folder(state, run)}/`, make it when you need it. It is deleted with your copy after the task is closed; "
            "what the person should keep goes into the project. No folders of your own in `$UML_STATE`.\n")


def drop_work(paths) -> None:
    """The working folders of the tasks whose copy is gone."""
    for where in (paths.state / WORK).glob("*"):
        run = core.read_json(paths.runs / f"{where.name}.json", None)
        if where.is_dir() and not where.is_symlink() and isinstance(run, dict) and run.get("cleaned") and not Path(run["worktree"]).is_dir():
            plain.remove(where)


def note_big(paths, now: float) -> None:
    """`big: [[folder, KB]]` beside what the cleanup remembers; once a day, it reads the whole tree."""
    import cleanup
    import worktree_gc
    old = core.read_json(cleanup.report_file(paths), None) or {}
    if now - float(old.get("big_at") or 0) < DAY:
        return
    found = [[p.name, worktree_gc.size_kb(p)] for p in paths.state.iterdir() if p.is_dir() and not p.is_symlink() and p.name not in OURS]
    core.write_json(cleanup.report_file(paths), {**old, "big": sorted((x for x in found if x[1] >= LARGE_KB), key=lambda x: -x[1]), "big_at": now})


def lines(paths) -> list[str]:
    """For `dispatch status`."""
    import cleanup
    out = [f"The copy of the closed task {rid} stays: {why}" for rid, why in cleanup.leftovers(paths).items()]
    big = [(n, kb) for n, kb in (core.read_json(cleanup.report_file(paths), None) or {}).get("big") or [] if (paths.state / n).is_dir()]
    if big:
        out.append(f"Nobody deletes these folders in {paths.state}: {', '.join(f'{n} {kb / 1024:.0f} MB' for n, kb in big)}. Ask the person before deleting: a list with sizes, one yes")
    return out
