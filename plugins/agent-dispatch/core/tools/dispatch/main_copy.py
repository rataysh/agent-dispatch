"""A lead in the main copy (`workspace: main` in the card): the engine needs the folders it made, and there is one set per machine.

The copy itself shows whether it is busy: it is not on branch main or has uncommitted changes.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fresh import Stale, fresh_base  # noqa: E402


class Busy(Exception):
    """The main copy cannot be taken; the text says why."""


def main_path(sh, any_checkout) -> Path:
    code, out, err = sh.git(any_checkout, "worktree", "list", "--porcelain")
    first = out.splitlines()[0] if code == 0 and out else ""
    if not first.startswith("worktree "):
        raise Busy(f"cannot find the main copy: {err.strip()[:200]}")
    return Path(first[len("worktree "):])


def take(sh, any_checkout, run_id: str, base: str = "main") -> dict:
    """Switch a free main copy to branch wt/<run>; busy — Busy."""
    path = main_path(sh, any_checkout)
    cur = sh.git(path, "rev-parse", "--abbrev-ref", "HEAD")[1].strip()
    if cur != "main":
        raise Busy(f"the main copy is busy with branch {cur}: this project has one lead per machine, "
                   "finish it (`dispatch merge`, `dispatch stop`)")
    if sh.git(path, "status", "--porcelain", "--untracked-files=no")[1].strip():
        raise Busy(f"the main copy {path} has uncommitted changes — commit them first")
    try:
        base = fresh_base(lambda *a: sh.git(path, *a), base)
    except Stale as e:
        raise Busy(str(e))
    branch = f"wt/{run_id}"
    code, _, err = sh.git(path, "checkout", "-b", branch, base)
    if code != 0:
        raise Busy(f"the main copy did not switch to {branch}: {err.strip()[:200]}")
    return {"path": str(path), "branch": branch}


def release(sh, run: dict) -> str:
    """After stop: the copy is on main again. Uncommitted changes are not touched. Returns a note or ''."""
    path, branch = run["worktree"], run["branch"]
    if sh.git(path, "rev-parse", "--abbrev-ref", "HEAD")[1].strip() != branch:
        return ""
    if sh.git(path, "status", "--porcelain", "--untracked-files=no")[1].strip():
        return f"the main copy still has uncommitted changes of branch {branch} — the copy is not returned to main"
    code, _, err = sh.git(path, "checkout", "main")
    if code != 0:
        return f"the main copy did not return to main: {err.strip()[:200]}"
    sh.git(path, "merge", "--ff-only", "refs/remotes/origin/main")
    sh.git(path, "branch", "-d", branch)  # -d: git does not delete an unmerged branch
    return ""
