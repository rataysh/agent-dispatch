"""A project that is an ordinary folder: no git, or git without a server. A row of repos.json turns it on:

    {"folders": {"notes": {"path": "~/Documents/notes"}}}

One agent at a time works right in the folder. A snapshot is taken before it starts (`<state>/snapshots/<run>/before`);
`dispatch undo <run>` shows what has changed since and with --apply brings the folder back, keeping what it takes away.
The card, rules and backlog lie in projects/<name>/ of the workshop; nothing of ours is added to the folder.
A researcher of Codex or Antigravity does not work there: it reads a disposable copy of the folder, so several may read at once, also while a lead works.
"""
from __future__ import annotations

import filecmp
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

import repos
import trust
import workshop

KEEP = 5                 # snapshots of one folder
MAX_FILES = 200_000
SPARE = 5 * 1024 ** 3    # what a snapshot must leave free on the disk


class Refused(ValueError):
    """The folder is not fit for an agent, or cannot be brought back; the text says why."""


def table(hub: Path) -> dict[str, Path]:
    """{project: folder} from the workshop's list."""
    text = repos.listed(Path(hub))
    known, out = repos.parse(text, workshop.main_copy(hub).parent), {}
    for name, row in json.loads(text).get("folders", {}).items():
        if name in known or not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", name) or not row.get("path", "").startswith(("~", "/")):
            raise repos.Broken(f"{repos.FILE}: folders: {name} — a lowercase name that is not in projects, and path: a full path or a path from ~")
        out[name] = Path(row["path"]).expanduser()
    return out


def real(path) -> Path:
    return Path(os.path.realpath(Path(path).expanduser()))


def nested(a: Path, b: Path) -> bool:
    return a == b or a in b.parents or b in a.parents


def require_fit(path: Path, *ours: Path) -> None:
    """ours — folders of the workshop itself: an agent must not work over them."""
    path = real(path)
    if not path.is_dir():
        raise Refused(f"no folder {path}")
    home = real(Path.home())
    if path == home or path in home.parents:
        raise Refused(f"{path} is too wide for a project: name the project's own folder")
    for own in ours:
        if nested(path, real(own)):
            raise Refused(f"{path} overlaps with {own}, a folder of the dispatcher itself")


def weigh(path: Path) -> int:
    """The size in bytes; too many files is a refusal, so is something that cannot be read."""
    def failed(error):
        raise Refused(f"cannot read {error.filename}: {error.strerror}")
    size = count = 0
    for where, dirs, files in os.walk(path, onerror=failed):
        count += len(dirs) + len(files)
        if count > MAX_FILES:
            raise Refused(f"{path} has more than {MAX_FILES} files: too much for a snapshot; make it a git repository with a server")
        for name in files:
            st = os.lstat(os.path.join(where, name))
            if not (stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode)):
                raise Refused(f"{os.path.join(where, name)} is not an ordinary file: a snapshot cannot keep it")
            size += st.st_size
    return size


def copy(source: Path, to: Path) -> None:
    """The folder as it is: links, rights and times. On APFS and similar disks it takes no space until files change."""
    to.mkdir(parents=True)
    flags = ["-Rpc"] if sys.platform == "darwin" else ["-a", "--reflink=auto"]
    done = subprocess.run(["cp", *flags, f"{source}/.", str(to)], capture_output=True, text=True)
    if done.returncode != 0:
        raise Refused(f"the snapshot of {source} failed: {done.stderr.strip()[-300:]}")


def look(root: Path) -> dict[str, os.stat_result]:
    out = {}
    for where, dirs, files in os.walk(root):
        for name in (*dirs, *files):
            path = os.path.join(where, name)
            out[os.path.relpath(path, root)] = os.lstat(path)
    return out


def same(a: Path, b: Path, x: os.stat_result, y: os.stat_result) -> bool:
    if x.st_mode != y.st_mode:
        return False
    if stat.S_ISLNK(x.st_mode):
        return os.readlink(a) == os.readlink(b)
    return stat.S_ISDIR(x.st_mode) or (x.st_size == y.st_size and filecmp.cmp(a, b, shallow=False))


def changes(before: Path, now: Path) -> dict[str, str]:
    """{path: added | changed | removed} since the snapshot, by content and rights."""
    old, new = look(before), look(now)
    out = {rel: "added" for rel in new.keys() - old.keys()}
    out.update({rel: "removed" for rel in old.keys() - new.keys()})
    out.update({rel: "changed" for rel in old.keys() & new.keys() if not same(before / rel, now / rel, old[rel], new[rel])})
    return dict(sorted(out.items()))


def drop(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif os.path.lexists(path):
        path.unlink()


def restore(before: Path, now: Path, aside: Path) -> dict[str, str]:
    """Bring the folder back to the snapshot; what was in it goes to `aside` first. The result is compared again."""
    copy(now, aside)
    found = changes(before, now)
    for rel in found:
        if found[rel] == "added" or stat.S_IFMT(os.lstat(before / rel).st_mode) != stat.S_IFMT((os.lstat(now / rel) if os.path.lexists(now / rel) else os.lstat(before / rel)).st_mode):
            drop(now / rel)
    for rel, how in found.items():  # sorted: a folder comes before what is in it
        source, target = before / rel, now / rel
        if how == "added":
            continue
        if source.is_dir() and not source.is_symlink():
            target.mkdir(exist_ok=True)
        else:
            drop(target)
            shutil.copy2(source, target, follow_symlinks=False)
    for rel, how in reversed(found.items()):
        if how != "added" and (before / rel).is_dir() and not (before / rel).is_symlink():
            shutil.copystat(before / rel, now / rel)
    if left := changes(before, now):
        raise Refused(f"not everything came back ({', '.join(list(left)[:5])}); what was there is in {aside}")
    return found


# ---------------------------------------------------------------- runs


def folder_of(run: dict) -> Path | None:
    return Path(run["plain"]["path"]) if run.get("plain") else None


def reads_a_copy(role: str, agent: str) -> bool:
    """Claude asks the person to trust every new folder, a copy too: its researcher stays in the folder itself."""
    return role == "research" and agent != "claude"


def disposable(source: Path, run: dict) -> dict:
    """The researcher's own copy of the folder, inside its copy of the workshop; cleanup removes it without looking for work in it."""
    at = Path(run["worktree"]) / repos.MOUNT / run["project"]
    clone(source, at)
    return {"of": str(source), "at": str(at)}


def prepare(path: Path, role: str, scope: str | None, base: str, paths, agent: str) -> Path:
    """Everything that can be said before anything is made."""
    path = real(path)
    if role == "worker" or scope or base != "main":
        raise Refused("a project without git takes one agent at a time over the whole folder: --role lead or research, without --scope and --base")
    require_fit(path, paths.state, workshop.main_copy(paths.hub), workshop.copies_dir(hub=paths.hub))
    if not reads_a_copy(role, agent) and (why := trust.missing(path, agent)):
        raise Refused(f"folder {path} {why}")
    return path


def free(sh, paths, path: Path) -> None:
    """Two agents in one folder would overwrite each other, and undo would take the work of both. One that has finished is closed."""
    import dispatch_core as core
    snap = core.snapshot(sh)
    for run in core.load_runs(paths):
        other = folder_of(run)
        if not other or not nested(path, real(other)) or not (run.get("state") == "starting" or run.get("terminal") in snap["terminals"]):
            continue
        status = core.read_status(paths, run["run_id"])
        if status.get("state") != "done" or not core.is_none(status.get("needs_owner")):
            raise Refused(f"{run['run_id']} \"{run.get('title')}\" works in {other}: a folder without git takes one agent at a time. "
                          f"Wait for it, or `dispatch stop {run['run_id']}`")
        core.cmd_stop(sh, paths, run["run_id"])


def accept(sh, paths, run: dict, no_checks: bool, approved: str | None) -> str:
    """`dispatch merge` of such a run: the work is already in the folder; the checks pass — it is accepted."""
    import dispatch_core as core
    if approved:
        core.cmd_approve(paths, run["run_id"], "merge", approved)
        run = core.load_run(paths, run["run_id"])
    core.require_shippable(paths, run, approved or "in place")
    try:
        card = core.policy.card_from_main(sh, paths.hub, run["project"]) or {}
    except core.policy.Refused as e:
        raise core.DispatchError(f"not accepted: {e}")
    checks, note = card.get("checks"), "not checked: the card has no checks"
    if not no_checks and not core.is_none(checks):
        code, out, err = sh.run(["/bin/sh", "-c", checks], cwd=folder_of(run), timeout=3600)
        if code != 0:
            raise core.DispatchError(f"check `{checks}` failed (code {code}) — not accepted:\n" + "\n".join((out + err).strip().splitlines()[-15:]))
        note = f"check `{checks}` passed"
    with core.edit_run(paths, run["run_id"]) as run:
        core.require_shippable(paths, run, approved or "in place")
        core.policy.use_approvals(run, "merge")
        run.pop("show_first", None)
        run.update(state="merged", merged_at=core.now_iso())
    return f"in the folder {folder_of(run)}; {note}"


def clone(path: Path, to: Path) -> None:
    """An exact copy, compared file by file; nothing is left of one that failed."""
    if weigh(path) + SPARE > shutil.disk_usage(next(p for p in to.parents if p.is_dir())).free:
        raise Refused(f"not enough disk for a snapshot of {path}")
    copy(path, to)
    if found := changes(to, path):
        shutil.rmtree(to, ignore_errors=True)
        raise Refused(f"{path} was changing during the snapshot ({', '.join(list(found)[:3])}): try again")


def take(state: Path, run_id: str, path: Path, runs: list[dict]) -> dict:
    """The snapshot before the work; older ones of the same folder are pushed out."""
    before = state / "snapshots" / run_id / "before"
    for lost in (state / "snapshots").glob("*"):  # a start that failed after its snapshot left no run
        if not (state / "runs" / f"{lost.name}.json").exists():
            shutil.rmtree(lost, ignore_errors=True)
    try:
        clone(path, before)
    except Refused:
        shutil.rmtree(before.parent, ignore_errors=True)
        raise
    mine = [r for r in runs if folder_of(r) and real(folder_of(r)) == real(path) and Path(r["plain"]["snapshot"]).is_dir()]
    for old in mine[:max(0, len(mine) - KEEP + 1)]:
        shutil.rmtree(Path(old["plain"]["snapshot"]).parent, ignore_errors=True)
    return {"path": str(path), "snapshot": str(before)}


def undo(run: dict, apply: bool, later: list[dict]) -> list[str]:
    """What has changed in the folder since the run began; apply — bring it back."""
    path, before = folder_of(run), Path((run.get("plain") or {}).get("snapshot") or "/nonexistent")
    if path is None:
        raise Refused(f"{run['run_id']} worked in git: undo is `git revert` there")
    if not before.is_dir():
        raise Refused(f"the snapshot of {run['run_id']} is gone: only the last {KEEP} of a folder are kept")
    also = [f"The work of {', '.join(r['run_id'] for r in later)} came after it and goes too."] if later else []
    if not apply:
        found = changes(before, path)
        rows = [f"- {how}: {rel}" for rel, how in list(found.items())[:50]] + ([f"- and {len(found) - 50} more"] if len(found) > 50 else [])
        return [f"{path}: {len(found)} changes since {run['run_id']} began, the person's own edits included.", *rows, *also,
                *([f"Bring it back: dispatch undo {run['run_id']} --apply"] if found else [])]
    aside = before.parent / f"undone-{time.strftime('%Y%m%d-%H%M%S')}"
    found = restore(before, path, aside)
    return [f"{path} is as it was before {run['run_id']}: {len(found)} changes taken back, compared file by file.", *also, f"What was there: {aside}"]


def cmd_undo(sh, paths, run_id: str, apply: bool) -> list[str]:
    import dispatch_core as core
    run, runs = core.load_run(paths, run_id), core.load_runs(paths)
    if run.get("disposable"):
        raise core.DispatchError(f"{run_id} only read a copy of {run['disposable']['of']}: there is nothing to undo")
    path = folder_of(run)
    later = [r for r in runs if path and folder_of(r) and nested(real(folder_of(r)), real(path)) and (r.get("started") or "") > (run.get("started") or "")]
    try:
        with core.file_lock(paths.state / "locks" / "workers.lock", wait=core.RUN_LOCK_WAIT):
            alive = core.snapshot(sh)["terminals"]
            if apply and (busy := [r["run_id"] for r in (run, *later) if r.get("terminal") in alive]):
                raise Refused(f"an agent is still open in this folder: first `dispatch stop {busy[0]}`")
            return undo(run, apply, later)
    except Refused as e:
        raise core.DispatchError(str(e))
