"""A script this very Bash line has just written, or one that lies in a temporary folder: what it does is judged like code in the line. shell_lines.py asks it. Not a hook itself.

A script of a project is not opened: it was looked at when it came there, and its tests do odd things on purpose."""
from __future__ import annotations

import os
from pathlib import Path
import re
import tempfile

from code_lines import language

LARGEST = 200_000
VALUED = {"python": ("-W", "-X"), "node": ("-r", "--require", "--import", "--loader"), "shell": ("-o", "+o", "-O", "+O", "--rcfile", "--init-file")}
KINDS = {".py": "python", ".js": "node", ".mjs": "node", ".cjs": "node", ".ts": "node", ".mts": "node", ".sh": "shell", ".bash": "shell", ".zsh": "shell"}
SHELLS = ("sh", "bash", "zsh", "dash")


def targets(words: list[str]) -> list[str]:
    """Where `cat > file <<E`, `tee file <<E` and `echo … > file` put the text."""
    name, out = os.path.basename(words[0]) if words else "", []
    if name not in ("cat", "tee", "echo", "printf"):
        return []
    for i, w in enumerate(words):
        if m := re.fullmatch(r"1?>{1,2}\|?(.*)", w, re.S):
            out += [m[1]] if m[1] else words[i + 1:i + 2]
        elif i and name == "tee" and not w.startswith(("-", "<", ">")) and not re.fullmatch(r"\d*[<>]+", words[i - 1]):
            out.append(w)
    return out


def place(word: str, here: Path) -> str:
    return os.path.normpath(here / os.path.expanduser(os.path.expandvars(word)))


def temporary(path: str) -> str | None:
    """The text of a small script in a temporary folder; None in a repository there: a copy of a project."""
    real = Path(os.path.realpath(path))
    root = next((r for r in (Path(os.path.realpath(t)) for t in (tempfile.gettempdir(), "/tmp")) if r in real.parents), None)
    try:
        if root is None or not real.is_file() or real.stat().st_size > LARGEST or any((p / ".git").exists() for p in real.parents if root in p.parents):
            return None
        return real.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None


def script_of(argv: list[str], here: Path, made: dict[str, list[str]]) -> tuple[str, list[str], list[str]] | None:
    """(python | node | shell, the texts it may have, its words) of a command that runs a script we can see."""
    name, at = os.path.basename(argv[0]), 1
    kind = "shell" if name in (*SHELLS, "source", ".") else language(name)
    if kind:
        while at < len(argv) and argv[at].startswith(("-", "+")):
            if argv[at] == "-" or re.fullmatch(r"-[A-Za-z]*[cme]" if kind == "python" else r"-[a-z]*c|-s" if kind == "shell" else r"-e|-p|-pe|--eval|--print|--test", argv[at]) and not (kind == "shell" and argv[at] == "-e"):
                return None
            at += 2 if argv[at] in VALUED[kind] or kind == "shell" and re.fullmatch(r"[-+][a-z]*o", argv[at]) else 1
        if at >= len(argv) or re.match(r"\d*[<>]", argv[at]):  # bash < a.sh
            fed = next((w.lstrip("<") or "".join(argv[i + 1:i + 2]) for i, w in enumerate(argv) if re.match(r"<(?!<)", w)), None)
            if not fed:
                return None
            argv, at = [*argv[:at], fed], at
    elif "/" in argv[0]:
        at = 0
    else:
        return None
    path = place(argv[at], here)
    texts = made.get(path) or [t for t in (temporary(path),) if t is not None]
    if not texts:
        return None
    if not kind:
        first = texts[0].partition("\n")[0] if texts[0].startswith("#!") else ""
        kind = "python" if "python" in first else "node" if "node" in first else "shell" if first or "\0" not in texts[0] else None
        kind = kind if first else KINDS.get(os.path.splitext(path)[1], kind)
    return (kind, texts, argv[at + 1:]) if kind else None
