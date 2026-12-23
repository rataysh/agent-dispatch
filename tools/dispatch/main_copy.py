"""A lead in the main copy (`workspace: main` in the card): the engine needs the folders it made, and there is one set per machine.

The copy itself shows whether it is busy: it is not on branch main or has uncommitted changes.
"""
from __future__ import annotations

import os
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fresh import Stale, fresh_base  # noqa: E402


KEEP = "--no-overwrite-ignore"  # git's default replaces an ignored file in silence, and there it may be the only copy


class Busy(Exception):
    """The main copy cannot be taken; the text says why."""


def line(text: str) -> str:
    return " ".join(text.split())[:300]


def forward(sh, path, tip: str) -> str:
    """Bring a checkout somebody works in up to `tip`. '' or why it stayed as it was: neither a file git does not have nor an edit is touched."""
    code, out, err = sh.git(path, "merge", "--ff-only", KEEP, "--no-autostash", tip)
    return "" if code == 0 else line(err or out)


def in_the_way(sh, path, trunk: str) -> list[str]:
    """Files here that git does not have and a rebase onto trunk (or a merge of it) would write over: it knows no KEEP. [] — none; cannot tell — Busy.

    On its way git puts here every file of trunk and whatever any commit of the two sides touched, what the branch deletes included."""
    def git(*args, fine=(0,)):
        code, out, err = sh.git(path, *args)
        if code not in fine:
            raise Busy(f"cannot tell which files of {path} git would write over: {line(err or out) or f'git {args[0]}, code {code}'}")
        return code, out

    def names(*args):
        return {n.strip("\n") for n in git(*args, "-z")[1].split("\0") if n.strip("\n")}

    if git("merge-base", "--is-ancestor", trunk, "HEAD", fine=(0, 1))[0] == 0:
        return []  # trunk is inside already: onto_main.put writes nothing
    one_case = git("config", "--type=bool", "core.ignorecase", fine=(0, 1))[1].strip() == "true"

    def key(name):  # on such a disk File and file are one file
        return unicodedata.normalize("NFC", name).casefold() if one_case else name

    ours = {key(n) for n in names("ls-files")}
    coming = names("ls-tree", "-r", "--name-only", "--full-tree", trunk) | names(
        "log", "--diff-merges=separate", "--no-show-signature", "--no-relative", "--format=", "--name-only", "--no-renames", f"{trunk}...HEAD")
    found = set()
    for name in coming:
        if key(name) in ours:
            continue
        for part in (*reversed(Path(name).parents[:-1]), Path(name)):
            at = Path(path) / part
            if at.is_symlink() or not at.is_dir():  # the file itself, or a file where a folder is to be
                found |= {str(part)} if os.path.lexists(at) and key(str(part)) not in ours else set()
                break
        else:  # a folder where a file is to be
            found |= names("ls-files", "--others", "--", f":(literal){name}")
    return sorted(found)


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
    code, edits, err = sh.git(path, "status", "--porcelain", "--untracked-files=no")
    if code != 0:
        raise Busy(f"cannot tell whether the main copy {path} has uncommitted changes: {line(err)}")
    if edits.strip():
        raise Busy(f"the main copy {path} has uncommitted changes — commit them first")
    try:
        base = fresh_base(lambda *a: sh.git(path, *a), base)
    except Stale as e:
        raise Busy(str(e))
    branch = f"wt/{run_id}"
    code, _, err = sh.git(path, "checkout", KEEP, "-b", branch, base)
    if code != 0:
        raise Busy(f"the main copy did not switch to {branch}: {line(err)}")
    return {"path": str(path), "branch": branch}


def release(sh, run: dict) -> str:
    """After stop: the copy is on main again. Uncommitted changes are not touched. Returns a note or ''."""
    path, branch = run["worktree"], run["branch"]
    if sh.git(path, "rev-parse", "--abbrev-ref", "HEAD")[1].strip() != branch:
        return ""
    code, edits, err = sh.git(path, "status", "--porcelain", "--untracked-files=no")
    if code != 0:
        return f"cannot tell whether the main copy has uncommitted changes — it is not returned to main: {line(err)}"
    if edits.strip():
        return f"the main copy still has uncommitted changes of branch {branch} — the copy is not returned to main"
    code, _, err = sh.git(path, "checkout", KEEP, "main")
    if code != 0:
        return f"the main copy did not return to main: {line(err)}"
    why = forward(sh, path, "refs/remotes/origin/main")
    sh.git(path, "branch", "-d", branch)  # -d: git does not delete an unmerged branch
    return f"the main copy is on main, but not on the latest one: {why}" if why else ""
