"""Cleanup of copies and terminals of closed runs: `dispatch stop`, `dispatch clean` and the watcher.

tools/worktree-gc/rules.py decides whether a copy may be deleted; here — when a run is closed and whose terminal to close.
"""
from __future__ import annotations

import datetime as dt
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "worktree-gc"))
import dispatch_core as core  # noqa: E402
import leftovers as left_folders  # noqa: E402
import plain  # noqa: E402
import rules  # noqa: E402
import worktree_gc  # noqa: E402

QUIET_SEC = 3600    # for so long after the task ends the terminal still waits for the dispatcher's words
SWEEP_SEC = 1800    # how often the watcher cleans up
SOON_SEC = 300      # and when a merge was in the way
BUDGET_SEC = 20.0   # do not hold the watcher longer: the rest is for next time
CLOSE_WAIT = 20.0   # how long to wait for the program of a closed terminal to exit


def report_file(paths) -> Path:
    return paths.state / "cleanup.json"


def leftovers(paths) -> dict:
    """{run: why its copy is not removed} — only those whose copy is still there."""
    left = (core.read_json(report_file(paths), None) or {}).get("left") or {}
    runs = {r["run_id"]: r for r in core.load_runs(paths)}
    return {rid: why for rid, why in left.items() if rid in runs and Path(runs[rid]["worktree"]).is_dir()}


def last_sign(paths, run: dict, agent: dict | None) -> float:
    """The time of the run's last trace: its status, a message to it, an event of the agent, a merge."""
    marks = [float((agent or {}).get("updatedAt") or 0) / 1000, float(core.read_json(paths.sent / f"{run['run_id']}.json", 0) or 0)]
    status = paths.status / f"{run['run_id']}.md"
    marks.append(status.stat().st_mtime if status.is_file() else 0)
    for key in ("merged_at", "stopped", "started"):
        try:
            marks.append(dt.datetime.fromisoformat(run[key]).timestamp())
        except (KeyError, TypeError, ValueError):
            pass
    return max(marks)


def copy_parts(paths, where: Path, fresh: bool) -> list[tuple]:
    """[(main copy, worktree, origin has just answered)]: the repositories inside the run's copy, and the copy itself last."""
    def tree_of(any_copy: Path, path: Path) -> tuple:
        trees = rules.list_worktrees(any_copy)
        tree = next((t for t in trees if t.path.resolve() == path.resolve()), None)
        if tree is None:
            raise RuntimeError("git does not know this copy")
        return trees[0].path, tree

    inside = sorted(p for p in (where / rules.repos.MOUNT).glob("*") if (p / ".git").is_file())
    out = [(*found, rules.refresh(found[0])) for found in (tree_of(p, p) for p in inside)]
    return [*out, (*tree_of(paths.hub, where), fresh)]


def clean_copy(sh, paths, run: dict, close: bool, fresh: bool, sleep=time.sleep) -> str:
    if not run.get("repo"):
        return clean_free(sh, paths, run, close, fresh, sleep)
    with core.file_lock(paths.state / f"merge-{run['repo']['name']}.lock", wait=0):  # the merge queue of its repository
        return clean_free(sh, paths, run, close, fresh, sleep)


def drop_disposable(sh, run: dict, close: bool, sleep=time.sleep) -> str:
    """The folder's copy a researcher read: made to be thrown away, so nobody looks for work in it. '' — gone, otherwise why it stays."""
    where = Path(run["worktree"]) / rules.repos.MOUNT
    if not run.get("disposable") or not where.is_dir():
        return ""
    if why := rules.run_on(rules.Worktree(Path(run["worktree"])))[1]:
        return f"{rules.Keep.RUN_OPEN.value} [{why}]"
    if close and run.get("terminal"):
        core.close_terminal(sh, run)
    waited = 0.0
    while (opened := rules.open_paths()) is None or rules.in_use(rules.Worktree(where), opened):
        if opened is None or waited >= CLOSE_WAIT:
            return (rules.Keep.NO_LSOF if opened is None else rules.Keep.IN_USE).value
        sleep(2.0)
        waited += 2.0
    where.unlink() if where.is_symlink() else plain.remove(where, quiet=False)
    return ""


def clean_free(sh, paths, run: dict, close: bool, fresh: bool, sleep=time.sleep) -> str:
    """Remove the copy of a closed run; '' — removed, otherwise why it stays. close — its terminal may be closed."""
    if run.get("main_copy"):
        return rules.Keep.MAIN.value
    where = Path(run["worktree"])
    if not where.is_dir():
        return ""
    if why := drop_disposable(sh, run, close, sleep):
        return why
    try:
        parts = copy_parts(paths, where, fresh)
    except RuntimeError as e:
        return core.clip(str(e), 160)

    def look() -> list:
        opened = rules.open_paths()
        for main, tree, known in parts:
            rules.judge(main, tree, Path(os.getcwd()), time.time(), known, opened, nested=True)
        return list(dict.fromkeys(k for _, tree, _ in parts for k in tree.keep))

    keep = look()
    if close and run.get("terminal") and keep in ([], [rules.Keep.IN_USE]):
        core.close_terminal(sh, run)
        close = False
        keep = look()
    waited = 0.0
    while not close and keep == [rules.Keep.IN_USE] and waited < CLOSE_WAIT:
        sleep(2.0)
        waited += 2.0
        keep = look()
    log: list[str] = []
    if keep:
        return next(tree.why() for _, tree, _ in parts if tree.keep)
    if any(worktree_gc.keep_files(tree, log) is None for _, tree, _ in parts):  # before the first deletion: all or nothing is removed
        return log[-1]
    for main, tree, _ in parts:  # nested repositories first, the workshop's copy last
        if not worktree_gc.remove(main, tree, log):
            return log[-1]
    with core.edit_run(paths, run["run_id"]) as saved:
        saved["cleaned"] = core.now_iso()
        if saved.get("state") in core.ACTIVE_RUN_STATES:
            saved.update(state="stopped", stopped=core.now_iso())
    return ""


def after_stop(sh, paths, run: dict, sleep=time.sleep) -> str:
    """The terminal is already closed by the dispatcher or by the worker's lead: the hour of silence is not needed."""
    if not Path(run["worktree"]).is_dir():
        return ""
    try:
        with core.file_lock(paths.state / "merge.lock", wait=0):
            why = clean_copy(sh, paths, run, False, rules.refresh(paths.hub), sleep)
    except (core.DispatchError, OSError, RuntimeError) as e:
        why = core.clip(str(e), 160)
    note_left(paths, {run["run_id"]: why})
    left_folders.drop_work(paths)
    return f"the copy stays: {why}" if why else "the copy is removed"


def note_left(paths, done: dict, at: float | None = None) -> None:
    """Write down what stays and why: recover shows it."""
    old = core.read_json(report_file(paths), None) or {}
    left = {k: v for k, v in {**leftovers(paths), **done}.items() if v}
    core.write_json(report_file(paths), {**old, "at": old.get("at", 0) if at is None else at, "left": left})


def closed_runs(paths, snap: dict, now: float, quiet: float = QUIET_SEC) -> list[dict]:
    """Runs whose task is closed and whose agent is silent, while the copy is still there."""
    out = []
    for run in core.load_runs(paths):
        where = Path(run.get("worktree") or "/nonexistent")
        if run.get("machine") or run.get("main_copy") or not where.is_dir():  # a helper cleans up its own
            continue
        if rules.run_on(rules.Worktree(where))[1]:
            continue
        state, agent = core.agent_state(run, snap)
        if state in ("working", "waiting", "blocked") or now - last_sign(paths, run, agent) < quiet:
            continue
        out.append(run)
    return out


def sweep(sh, paths, snap: dict | None, only: list[str] | None = None, now: float | None = None, sleep=time.sleep,
          budget: float = BUDGET_SEC) -> dict:
    """Remove copies and terminals of closed runs. {run: '' or why it stays}. only — the named ones, without the hour of silence."""
    now = time.time() if now is None else now
    if snap is None:
        return {}  # cannot see who is working
    runs, done = closed_runs(paths, snap, now, 0 if only else QUIET_SEC), {}
    if only:
        runs = [r for r in runs if r["run_id"] in only]
    known, began, at = leftovers(paths), time.monotonic(), now
    runs.sort(key=lambda r: r["run_id"] in known)  # already known refusals go to the end of the queue
    if runs:
        with core.file_lock(paths.state / "merge.lock", wait=0):  # a merge changes the copy: wait for the next time
            fresh = rules.refresh(paths.hub)
            for run in runs:
                if not only and time.monotonic() - began > budget:
                    break
                try:
                    done[run["run_id"]] = clean_copy(sh, paths, run, True, fresh, sleep)
                except core.Busy as e:  # held for seconds: not a reason to wait for the next turn
                    done[run["run_id"]], at = core.clip(str(e), 160), now - SWEEP_SEC + SOON_SEC
                except (core.DispatchError, OSError, RuntimeError) as e:
                    done[run["run_id"]] = f"cleanup failed: {core.clip(str(e), 160)}"
    note_left(paths, done, at)
    left_folders.drop_work(paths)
    left_folders.note_big(paths, now)
    return {**{rid: "the task is not closed, the agent works or the copy is gone" for rid in only or () if rid not in done}, **done}


def sweep_if_due(sh, paths, snap: dict | None, now: float | None = None) -> None:
    """From the watcher: once in SWEEP_SEC; a failed cleanup must not wake the dispatcher."""
    now = time.time() if now is None else now
    if snap is None or now - float((core.read_json(report_file(paths), None) or {}).get("at") or 0) < SWEEP_SEC:
        return
    try:
        sweep(sh, paths, snap, now=now)
    except core.Busy:
        return  # a merge is going on: try again at the next poll
    except Exception as e:  # noqa: BLE001 — the watcher matters more than the cleanup; the reason is in recover
        note_left(paths, {r["run_id"]: f"cleanup failed: {core.clip(str(e), 160)}" for r in closed_runs(paths, snap, now)}, now)


def preview(paths, snap: dict, only: list[str] = ()) -> list[str]:
    """A dry run: what would be removed now (also before the hour of silence) and what would stay."""
    fresh, opened, out = rules.refresh(paths.hub), rules.open_paths(), []
    for run in closed_runs(paths, snap, time.time(), 0):
        if only and run["run_id"] not in only:
            continue
        try:
            parts = copy_parts(paths, Path(run["worktree"]), fresh)
        except RuntimeError:
            continue
        for main, tree, known in parts:
            rules.judge(main, tree, Path(os.getcwd()), time.time(), known, opened, nested=True)
            if run.get("disposable"):  # its copy of the folder goes first, whatever is in it
                tree.keep = [k for k in tree.keep if k not in (rules.Keep.DIRTY, rules.Keep.FILES)]
            if tree.keep == [rules.Keep.IN_USE] and core.agent_state(run, snap)[0] != "no terminal":
                tree.keep = []  # it is its own terminal; if it is not, the cleanup stops
        tree = next((t for _, t, _ in parts if t.keep), parts[-1][1])  # one line per copy: the first reason to stay
        tree.size_kb = worktree_gc.size_kb(Path(run["worktree"]))
        out.append(worktree_gc.verdict_line(tree))
    return out or ["No closed tasks with a copy left."]
