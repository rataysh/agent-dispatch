"""`dispatch undo <run>`: an ordinary folder (plain.py) as it was before the run.

First it shows what has changed since the snapshot and a code of that list; `--apply <code>` brings back exactly that and keeps what it takes away.
Another folder at the same path, a link, or any change after the list is a refusal: nobody has agreed to that.
"""
from __future__ import annotations

import contextlib
import hashlib
import os
import secrets
import shutil
import stat
import time
from pathlib import Path

from plain import KEEP, Refused, changes, copy, folder_of, identity, nested, real, remove, same

SHOWN = 50               # rows of the list on the screen; the whole of it is in a file


@contextlib.contextmanager
def held(path: Path, root: dict | None):
    """The working folder is the project's, by its open handle: what is later put at the same path is not touched. root — identity at the start."""
    gone = (f"{path} is not the folder the agent worked in: it was moved, replaced or became a link. Nothing is changed. "
            "Put the folder back, or take what you need from the snapshot by hand")
    try:
        handle = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError as e:
        raise Refused(gone) from e
    was = None
    try:
        if os.path.realpath(path) != str(path) or root and identity(os.fstat(handle)) != root:
            raise Refused(gone)
        was = os.open(".", os.O_RDONLY)
        os.fchdir(handle)
        yield Path(".")
    finally:
        if was is not None:
            os.fchdir(was)
            os.close(was)
        os.close(handle)


def fingerprint(found: dict[str, str], now: Path, *more: str) -> str:
    """The consent is to this very list and these very contents: anything else gives another code."""
    total = hashlib.sha256("\0".join(more).encode())
    for rel, how in found.items():
        total.update(f"\0{how}\0{rel}\0".encode(errors="surrogateescape"))
        if how == "removed":
            continue
        path = now / rel
        st = os.lstat(path)
        total.update(f"{st.st_mode}\0".encode())
        if stat.S_ISLNK(st.st_mode):
            total.update(os.readlink(path).encode(errors="surrogateescape"))
        elif stat.S_ISREG(st.st_mode):
            with open(path, "rb") as f:
                total.update(hashlib.file_digest(f, "sha256").digest() if hasattr(hashlib, "file_digest") else hashlib.sha256(f.read()).digest())
    return total.hexdigest()[:12]


@contextlib.contextmanager
def writable(folder: Path):
    """A folder closed to writing (0555) is opened for one step and closed again, so that a stop half-way leaves its rights as they were."""
    mode = stat.S_IMODE(os.lstat(folder).st_mode)
    if mode & 0o300 == 0o300:
        yield
        return
    os.chmod(folder, mode | 0o300)
    try:
        yield
    finally:
        os.chmod(folder, mode)


def drop(rel: str, now: Path, aside: Path) -> None:
    """Remove one thing, and only what is already kept aside: a folder goes when it is empty, a file when it is the same as there."""
    path, kept = now / rel, aside / rel
    if any((now / p).is_symlink() for p in Path(rel).parents) or not os.path.lexists(kept) or not same(kept, path, os.lstat(kept), os.lstat(path)):
        raise Refused(f"{rel} has just changed")
    with writable(path.parent):
        if stat.S_ISDIR(os.lstat(path).st_mode):
            path.rmdir()
        else:
            path.unlink()


def restore(before: Path, now: Path, aside: Path, agreed: str, *more: str) -> dict[str, str]:
    """Bring the folder back to the snapshot; what was in it goes to `aside` first. Only the changes the person agreed to. The result is compared again."""
    copy(now, aside)
    found = changes(before, now)
    if changes(aside, now) or fingerprint(found, aside, *more) != agreed:
        remove(aside)
        raise Refused("the folder has changed since the list was shown. Nothing is brought back: look at the new list and agree to it")
    try:
        for rel in reversed(found):  # what is in a folder goes before the folder
            if found[rel] == "added" or found[rel] == "changed" and stat.S_IFMT(os.lstat(before / rel).st_mode) != stat.S_IFMT(os.lstat(now / rel).st_mode):
                drop(rel, now, aside)
        for rel, how in found.items():  # sorted: a folder comes before what is in it
            source, target = before / rel, now / rel
            if how == "added":
                continue
            if source.is_dir() and not source.is_symlink():
                if not target.is_dir():
                    with writable(target.parent):
                        target.mkdir()
                continue
            if os.path.lexists(target):
                drop(rel, now, aside)
            if any((now / p).is_symlink() for p in Path(rel).parents):
                raise Refused(f"{rel} has just changed")
            with writable(target.parent):
                shutil.copy2(source, target, follow_symlinks=False)
        for rel, how in reversed(found.items()):
            if how != "added" and (before / rel).is_dir() and not (before / rel).is_symlink():
                shutil.copystat(before / rel, now / rel)
        left = changes(before, now)
    except (OSError, Refused) as e:
        raise Refused(f"stopped half-way: {e}. All that was in the folder is in {aside}") from e
    if left:
        raise Refused(f"not everything came back ({', '.join(list(left)[:5])}); what was there is in {aside}")
    return found


def undo(run: dict, agreed: str | None, later: list[dict]) -> list[str]:
    """What has changed in the folder since the run began and the code of this list; agreed — the code the person said yes to: bring it back."""
    path, before = folder_of(run), Path(os.path.abspath((run.get("plain") or {}).get("snapshot") or "/nonexistent"))
    if path is None:
        raise Refused(f"{run['run_id']} worked in git: undo is `git revert` there")
    if not before.is_dir():
        raise Refused(f"the snapshot of {run['run_id']} is gone: only the last {KEEP} of a folder are kept")
    others = [r["run_id"] for r in later]
    also = [f"The work of {', '.join(others)} came after it and goes too."] if later else []
    root = run["plain"].get("root")
    with held(path, root) as now:
        if agreed is None:
            found = changes(before, now)
            code = fingerprint(found, now, run["run_id"], *others)
            full = before.parent / "changes.txt"
            if len(found) > SHOWN:
                full.write_text("".join(f"{how}: {rel}\n" for rel, how in found.items()), encoding="utf-8", errors="surrogateescape")
            rows = [f"- {how}: {rel}" for rel, how in list(found.items())[:SHOWN]] + ([f"- and {len(found) - SHOWN} more, all of them: {full}"] if len(found) > SHOWN else [])
            return [f"{path}: {len(found)} changes since {run['run_id']} began, the person's own edits included.", *rows, *also,
                    *([] if root else ["This run began under an earlier version, which did not remember the folder itself: make sure it has not been moved or replaced since."]),
                    *([f"Bring exactly this back: dispatch undo {run['run_id']} --apply {code}"] if found else [])]
        if not agreed:
            raise Refused(f"first the list: `dispatch undo {run['run_id']}`; it ends with the command that brings exactly this list back")
        aside = before.parent / f"undone-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}"
        found = restore(before, now, aside, agreed, run["run_id"], *others)
    return [f"{path} is as it was before {run['run_id']}: {len(found)} changes taken back, compared file by file.", *also, f"What was there, kept until you delete it: {aside}"]


def cmd_undo(sh, paths, run_id: str, agreed: str | None) -> list[str]:
    import dispatch_core as core
    run, runs = core.load_run(paths, run_id), core.load_runs(paths)
    if run.get("disposable"):
        raise core.DispatchError(f"{run_id} only read a copy of {run['disposable']['of']}: there is nothing to undo")
    if agreed is not None:
        core.require_on(paths)
    path = folder_of(run)
    later = [r for r in runs if path and folder_of(r) and nested(real(folder_of(r)), real(path)) and (r.get("started") or "") > (run.get("started") or "")]
    try:
        with core.file_lock(paths.state / "locks" / "workers.lock", wait=core.RUN_LOCK_WAIT):
            alive = core.snapshot(sh)["terminals"]
            if agreed is not None and (busy := [r["run_id"] for r in (run, *later) if r.get("terminal") in alive]):
                raise Refused(f"an agent is still open in this folder: first `dispatch stop {busy[0]}`")
            if agreed is not None:
                core.require_on(paths)  # the wait for the lock may have been long
            return undo(run, agreed, later)
    except (Refused, OSError) as e:
        raise core.DispatchError(str(e))
