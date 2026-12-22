#!/usr/bin/env python3
"""Is everything in this repository in English? Finds Cyrillic letters in files, file names and commit messages.

  check.py staged            what is about to be committed (git hook pre-commit)
  check.py message <file>    the text of a commit (git hook commit-msg)
  check.py pushed            commits about to be pushed, from stdin of the git hook pre-push
  check.py commits <what>    every commit of `git rev-list <what>`: its files, their names and its text
  check.py text <text>       any text, such as the title of a pull request

It guards the repository of the tool itself, not the folder of a person who installed it: their tasks and answers may be in any language.
So it acts only where someone turned it on: `git config core.hooksPath tools/english/hooks`. Code 1 — found, 2 — could not check.
"""
from __future__ import annotations

import subprocess
import sys
import unicodedata

BLOCKS = (range(0x400, 0x530), range(0x1C80, 0x1C90), range(0x2DE0, 0x2E00), range(0xA640, 0xA6A0))
FIX = "This repository is in English only: write it in English. In a commit that already exists — amend it, a later fix leaves it in the history."


def git(*args: str, stdin: bytes | None = None) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True, input=stdin).stdout


def in_text(text: str) -> str | None:
    """Where the first letter is: `line 3: CYRILLIC SMALL LETTER A`."""
    for number, line in enumerate(text.split("\n"), 1):
        for ch in line:
            if any(ord(ch) in block for block in BLOCKS):
                return f"line {number}: {unicodedata.name(ch, hex(ord(ch)))}"
    return None


def in_files(listed: bytes, seen: set[str]) -> list[str]:
    """`git diff --raw -z --no-renames` → findings in the new names and contents."""
    out, parts = [], listed.split(b"\0")
    for head, name in zip(parts[::2], parts[1::2]):
        mode, blob, path = head.split()[1], head.split()[3].decode(), name.decode("utf-8", "replace")
        if where := in_text(path):
            out.append(f"file name {path}: {where}")
        if mode in (b"000000", b"160000") or blob in seen:  # deleted; another repository
            continue
        seen.add(blob)
        data = git("cat-file", "blob", blob)
        if b"\0" not in data and (where := in_text(data.decode("utf-8", "replace"))):
            out.append(f"{path}: {where}")
    return out


RAW = ("--raw", "-z", "--no-renames", "--no-abbrev", "--diff-filter=d")


def staged() -> list[str]:
    return in_files(git("diff", "--cached", *RAW), set())


def commits(*what: str) -> list[str]:
    out, seen = [], set()
    for sha in git("rev-list", *what).decode().split():
        found = in_files(git("diff-tree", "-r", "-m", "--root", "--no-commit-id", *RAW, sha), seen)
        if where := in_text(git("log", "-1", "--format=%B", sha).decode("utf-8", "replace")):
            found.append(f"commit message, {where}")
        out += [f"{sha[:9]} {x}" for x in dict.fromkeys(found)]
    return out


def pushed(lines: str) -> list[str]:
    """Every line: `<local ref> <local sha> <remote ref> <remote sha>`. What the remote already has is not looked at again."""
    out = []
    for local, sha, remote, have in (line.split() for line in lines.splitlines() if line.strip()):
        if where := in_text(remote):
            out.append(f"branch or tag {remote}: {where}")
        if sha.strip("0"):  # not a deletion
            known = have.strip("0") and subprocess.run(["git", "cat-file", "-e", have], capture_output=True).returncode == 0
            out += commits(sha, *([f"^{have}"] if known else []))
    return out


def main(args: list[str]) -> int:
    try:
        match args:
            case ["staged"]:
                found = staged()
            case ["message", path]:
                with open(path, encoding="utf-8", errors="replace") as f:
                    text = "\n".join("" if line.startswith("#") else line for line in f.read().split("\n"))  # hints of git, in the person's language
                found = [f"commit message, {where}"] if (where := in_text(text)) else []
            case ["pushed"]:
                found = pushed(sys.stdin.read())
            case ["commits", *what] if what:
                found = commits(*what)
            case ["text", text]:
                found = [where] if (where := in_text(text)) else []
            case _:
                print(__doc__, file=sys.stderr)
                return 2
    except (OSError, subprocess.CalledProcessError) as e:
        print(f"english: could not check: {(getattr(e, 'stderr', None) or b'').decode(errors='replace').strip() or e}", file=sys.stderr)
        return 2
    if found:
        print("english: Cyrillic letters found\n  " + "\n  ".join(found[:20]) + (f"\n  and {len(found) - 20} more" if len(found) > 20 else "") + f"\n{FIX}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
