"""A fresh base for a copy: a run from a branch behind origin/main would get old stack rules and old checks.

The merge is computed in git's object database (merge-tree), before the copy is made: working folders and the base branch do not change.
"""
from __future__ import annotations


class Stale(Exception):
    """Fresh main cannot be pulled into the base; the text says why and what to do."""


def fresh_base(git, base: str, trunk: str = "main") -> str:
    """trunk — the main branch's name. The commit for a new branch: `base` with fresh origin/main. git(*args) → (code, stdout, stderr)."""
    if git("remote", "get-url", "origin")[0] != 0:
        return base
    code, _, err = git("fetch", "origin", trunk)
    if code != 0:
        raise Stale(f"cannot compare with fresh origin/{trunk}, a start without the new rules is refused: {err.strip()[:200]}")
    main = git("rev-parse", f"refs/remotes/origin/{trunk}")[1].strip()
    if git("merge-base", "--is-ancestor", main, base)[0] == 0:
        return base
    if git("merge-base", "--is-ancestor", base, main)[0] == 0:
        return main
    code, out, err = git("merge-tree", "--write-tree", "--name-only", "--no-messages", base, main)
    lines = out.split("\n")
    if code == 1:
        files = ", ".join([x for x in lines[1:] if x][:5])
        raise Stale(f"branch {base} is behind origin/{trunk} and conflicts with it: {files}. Merge {trunk} into {base} or start from {trunk}")
    if code == 0:
        code, out, err = git("commit-tree", lines[0], "-p", base, "-p", main, "-m", f"merge: fresh {trunk} into the copy from {base}")
    if code != 0:
        raise Stale(f"{trunk} is not pulled into the copy from {base}: {err.strip()[:200]}")
    return out.strip()
