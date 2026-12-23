"""Lists of paths from git, exactly as the files are called: a name may hold a line break (LF, CR), spaces or bytes that are not UTF-8.

What is changed or removed by such a list needs the exact name: a trimmed one is another file. So the output is read as bytes with a zero byte
after every name, and one that does not look like that is refused, not guessed.
"""
from __future__ import annotations

import os
import subprocess


class Unclear(Exception):
    """git did not answer, or its answer is not a list of names."""


def output(cwd, *args: str, given: str | None = None, timeout: float = 300) -> bytes:
    try:
        done = subprocess.run(["git", *args], cwd=cwd, input=given.encode() if given is not None else None, stdin=subprocess.DEVNULL if given is None else None,
                              capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Unclear(f"git {args[0]}: {e}") from e
    if done.returncode != 0:
        raise Unclear(done.stderr.decode(errors="replace").strip() or f"git {args[0]}, code {done.returncode}")
    return done.stdout


def split(raw: bytes) -> list[str]:
    names = raw.split(b"\0")
    if names.pop() or not all(names):
        raise Unclear("the list of files from git is not clear")
    return [os.fsdecode(n) for n in names]


def listed(cwd, *args: str, given: str | None = None, timeout: float = 300) -> list[str]:
    """The names a git command gives; -z is among its arguments."""
    return split(output(cwd, *args, given=given, timeout=timeout))


def worktrees(cwd) -> list[dict[str, str]]:
    """Checkouts of the repository, the main one first: {"worktree": path, "branch": …, …}."""
    raw = output(cwd, "worktree", "list", "--porcelain", "-z", timeout=60)
    rows = [dict(os.fsdecode(line).partition(" ")[::2] for line in block.split(b"\0")) for block in raw.removesuffix(b"\0\0").split(b"\0\0")]
    if not all(row.get("worktree") for row in rows):
        raise Unclear("the list of checkouts from git is not clear")
    return rows


def shown(name: str) -> str:
    """For a message: a name with a line break in it stays on one line and is seen as it is."""
    return name if name.isprintable() else ascii(name)
