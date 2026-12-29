#!/usr/bin/env python3
"""Exact replacements in one file, all or none: `replace.py <file> [--times N] < blocks`. The blocks come on stdin:

    <<<<<<< OLD
    the text as it is in the file
    =======
    the new text
    >>>>>>> NEW

Every old text must be in the file exactly once (--times N — exactly N times). Zero, two, an empty old text or a broken block — refusal with the place, the file is not changed.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile

OPEN, MIDDLE, CLOSE = re.compile(r"<{7}(?: .*)?"), "=======", re.compile(r">{7}(?: .*)?")


class Refused(ValueError):
    """Nothing is written; the text says why."""


def blocks(text: str) -> list[tuple[str, str]]:
    out, old, new = [], None, None
    for no, line in enumerate(text.splitlines(keepends=True), 1):
        bare = line.rstrip("\r\n")
        if old is None:
            if OPEN.fullmatch(bare):
                old = []
            elif bare.strip():
                raise Refused(f"line {no} of the input is outside a block")
        elif new is None:
            if bare == MIDDLE:
                new = []
            elif OPEN.fullmatch(bare):
                raise Refused(f"line {no}: a second <<<<<<< before =======")
            else:
                old.append(line)
        elif CLOSE.fullmatch(bare):
            out.append(("".join(old), "".join(new)))
            old = new = None
        elif bare == MIDDLE:
            raise Refused(f"line {no}: a second ======= in one block")
        else:
            new.append(line)
    if old is not None:
        raise Refused("the last block is not closed with >>>>>>>")
    if not out:
        raise Refused("no blocks on stdin")
    return out


def places(text: str, old: str) -> list[int]:
    """Where it begins, always at the start of a line; overlapping ones too."""
    out, at = [], text.find(old)
    while at >= 0:
        if not at or text[at - 1] == "\n":
            out.append(at)
        at = text.find(old, at + 1)
    return out


def replace(text: str, edits: list[tuple[str, str]], times: int = 1) -> str:
    end = "" if text.endswith("\n") else "\r\n" if text.count("\r\n") == text.count("\n") > 0 else "\n"
    text += end  # without a line break at the end the last line would be unlike the others; it goes away again below
    for n, (old, new) in enumerate(edits, 1):
        if not old.strip():
            raise Refused(f"block {n}: the old text is empty")
        if text.count("\r\n") == text.count("\n") > 0:  # a file with the line ends of Windows keeps them
            old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
        found = places(text, old)
        if len(found) != times:
            lines = ", ".join(str(text.count("\n", 0, at) + 1) for at in found[:5])
            raise Refused(f"block {n}: found {len(found)} times{f' (lines {lines})' if found else ''}, needed {times}: {old.strip().splitlines()[0][:80]!r}")
        if any(b - a < len(old) for a, b in zip(found, found[1:])):
            raise Refused(f"block {n}: the places it was found in overlap, take more lines")
        for at in reversed(found):
            text = text[:at] + new + text[at + len(old):]
    return text.removesuffix(end) if end else text


def write(path: str, text: str) -> None:
    """Whole or not at all; the rights stay, a link stays a link."""
    path = os.path.realpath(path)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".replace-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.chmod(tmp, os.stat(path).st_mode & 0o7777)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--times", type=int, default=1)
    args = ap.parse_args(argv)
    try:
        edits = blocks(sys.stdin.read())
        with open(args.file, encoding="utf-8", newline="") as f:
            text = f.read()
        write(args.file, replace(text, edits, args.times))
    except (Refused, OSError, UnicodeDecodeError) as e:
        print(f"replace: {args.file} is not changed: {e}", file=sys.stderr)
        return 1
    print(f"{args.file}: {len(edits)} replaced")
    return 0


if __name__ == "__main__":
    sys.exit(main())
