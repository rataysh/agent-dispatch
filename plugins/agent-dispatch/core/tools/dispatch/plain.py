"""A project that is an ordinary folder: no git, or git without a server. A row of repos.json turns it on:

    {"folders": {"notes": {"path": "~/Documents/notes"}}}

One agent at a time works right in the folder. A snapshot is taken before it starts (`<state>/snapshots/<run>/before`), the way back is undo.py.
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
from pathlib import Path

import problems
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


def remove(folder: Path, quiet: bool = True) -> None:
    """Our own copy of a folder, with the folders in it that are closed to writing (0555): rmtree alone would leave them."""
    for where, dirs, _ in os.walk(folder) if not folder.is_symlink() else ():
        for path in (where, *(os.path.join(where, d) for d in dirs)):
            if not os.path.islink(path) and os.lstat(path).st_mode & 0o700 != 0o700:
                try:
                    os.chmod(path, 0o700)
                except OSError:
                    pass  # rmtree says what is wrong
    shutil.rmtree(folder, ignore_errors=quiet)


def look(root: Path) -> dict[str, os.stat_result]:
    def failed(error):
        raise Refused(f"cannot read {error.filename}: {error.strerror}")
    out = {}
    for where, dirs, files in os.walk(root, onerror=failed):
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


def identity(st: os.stat_result) -> dict:
    """Which folder it is, whatever it is called: the disk's number alone may change after a restart."""
    born = getattr(st, "st_birthtime", None)
    return {"inode": st.st_ino, **({"born": born} if born else {"disk": st.st_dev})}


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
    if agent == "antigravity" and role != "research":
        raise Refused("antigravity only reads an ordinary folder (--role research): its guards work only in the workshop's copy. To change files there — claude or codex")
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


def unaccepted(run: dict) -> list[str]:
    """What the folder has now and did not have before a run nobody accepted. The git history of the folder is not counted."""
    if not run.get("plain") or run.get("role") == "research" or run.get("merged_at") or not Path(run["plain"]["snapshot"]).is_dir():
        return []
    try:
        return [p for p in changes(Path(run["plain"]["snapshot"]), folder_of(run)) if p.split("/")[0] != ".git"]
    except (Refused, OSError):
        return []


def left_note(run: dict, left: list[str]) -> str:
    return left and (f"NOT ACCEPTED: the folder {folder_of(run)} differs from what it was before this run: {', '.join(left[:8])}{f' and {len(left) - 8} more' if len(left) > 8 else ''}. "
                     f"Nobody checked these changes; `dispatch undo {run['run_id']}` takes them back") or ""


def found(runs: list[dict], folder: Path) -> str:
    """For the brief of the next agent: runs in this folder ended without being accepted. The earliest of them since the last accepted one tells it all."""
    last, left = None, []
    for run in reversed([r for r in runs if folder_of(r) and real(folder_of(r)) == real(folder) and r.get("role") != "research"]):
        if run.get("merged_at"):
            break
        if now := unaccepted(run):
            last, left = run, now
    return left and (f"- **Unaccepted work is in the folder.** Run `{last['run_id']}` \"{last.get('title')}\" ended without being accepted, and since its start these have changed (the person's own edits may be "
                     f"among them): {', '.join(left[:12])}{f' and {len(left) - 12} more' if len(left) > 12 else ''}. Find out what it is before you build or release anything from here; not needed — say so, do not remove it yourself.\n") or ""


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
    if why := problems.of_folder(paths.state, folder_of(run), run["project"], core.stamp(run.get("started"))):
        raise core.DispatchError(f"not accepted: {why}")
    unnamed = problems.unnamed(paths.state, core.stamp(run.get("started")))
    checks, note = card.get("checks"), "not checked: the card has no checks"
    if not no_checks and not core.is_none(checks):
        code, out, err = sh.run(["/bin/sh", "-c", checks], cwd=folder_of(run), timeout=3600)
        if code != 0:
            raise core.DispatchError(f"check `{checks}` failed (code {code}) — not accepted:\n" + "\n".join((out + err).strip().splitlines()[-15:]))
        note = f"check `{checks}` passed"
    with core.edit_run(paths, run["run_id"]) as run:
        core.require_shippable(paths, run, approved or "in place")
        core.require_on(paths)
        core.policy.use_approvals(run, "merge")
        run.pop("show_first", None)
        run.update(state="merged", merged_at=core.now_iso())
    return f"in the folder {folder_of(run)}; {note}" + (f"; written since the start without a line `project: <name>`: {', '.join(unnamed)} — yours? Add it, with `{problems.FORM}`" if unnamed else "")


def clone(path: Path, to: Path) -> None:
    """An exact copy, compared file by file; nothing is left of one that failed."""
    if weigh(path) + SPARE > shutil.disk_usage(next(p for p in to.parents if p.is_dir())).free:
        raise Refused(f"not enough disk for a snapshot of {path}")
    copy(path, to)
    if found := changes(to, path):
        remove(to)
        raise Refused(f"{path} was changing during the snapshot ({', '.join(list(found)[:3])}): try again")


def take(state: Path, run_id: str, path: Path) -> dict:
    """The snapshot before the work; prune() pushes out the older ones once the agent has started."""
    before = state / "snapshots" / run_id / "before"
    for lost in (state / "snapshots").glob("*"):  # a start that failed after its snapshot left no run
        if not (state / "runs" / f"{lost.name}.json").exists() and not any(lost.glob("undone-*")):
            remove(lost)
    root = identity(os.stat(path))
    try:
        clone(path, before)
    except Refused:
        remove(before.parent)
        raise
    return {"path": str(path), "snapshot": str(before), "root": root}


def prune(runs: list[dict], path: Path) -> None:
    """The last KEEP snapshots of the folder stay. What an undo took away stays too: it may be the only copy."""
    mine = [r for r in runs if folder_of(r) and real(folder_of(r)) == real(path) and Path(r["plain"]["snapshot"]).is_dir()]
    for old in mine[:max(0, len(mine) - KEEP)]:
        gone = Path(old["plain"]["snapshot"])
        remove(gone)
        if not any(gone.parent.glob("undone-*")):
            remove(gone.parent)
