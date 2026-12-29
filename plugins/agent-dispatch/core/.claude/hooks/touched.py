"""Which files a simple command names, writes or takes away: for the guards of the state folder. Not a hook itself."""
from __future__ import annotations

import fnmatch
import os
from pathlib import Path
import re

from shell_lines import REDIRECT, Quoted, no_redirects

WRITERS = ("tee", "sed", "rm", "mv", "cp", "ln", "install", "touch", "chmod", "truncate", "dd", "rsync", "mkdir", "replace.py")
LAST_ONLY = ("cp", "ln", "install", "rsync")  # the last word is where they write
INTO = ("cp", "mv", "ln", "install", "rsync")  # into a folder: the file there is the one that is written
PATTERN = {"grep", "egrep", "rg", "ag", "sed", "awk", "jq"}  # the first word is what to look for, not a file
VALUES = {"cut": ("-d", "-f", "-c", "-b"), "sort": ("-k", "-t"), "head": ("-n", "-c"), "tail": ("-n", "-c"), "grep": ("-A", "-B", "-C", "-m"), "egrep": ("-A", "-B", "-C", "-m"), "rg": ("-A", "-B", "-C", "-m", "-g", "-t")}
WITH_ELSE = re.compile(r"\$\{(\w+)(?::?([-=?+])([^{}]*))\}")  # ${X:?}, ${X:-other}
BRACES = re.compile(r"\{([^{}]*,[^{}]*)\}")


def operands(argv: list[str]) -> list[str]:
    """The files a reading command names, without its options, their values and what it looks for."""
    program, words, skip, args = os.path.basename(argv[0]), [], False, no_redirects(argv)[1:]
    for a in args:
        if not skip and a and not a.startswith("-"):
            words.append(a)
        skip = not skip and a in VALUES.get(program, ())
    if program in PATTERN and not any(re.match(r"-[A-Za-z]*[ef]$|--(?:regexp|expression|file)\b", a) for a in args):
        words = words[1:]
    return words


def spelled(word: str, env=None) -> list[str]:
    """The word as the shell reads it: ${X:?}, ${X:-y}, $X, ~ and {a,b}. A mask stays a mask."""
    env = os.environ if env is None else env
    word = WITH_ELSE.sub(lambda m: (m[3] if env.get(m[1]) else "") if m[2] == "+" else env.get(m[1]) or (m[3] if m[2] in "-=" else ""), word)
    words = [os.path.expanduser(os.path.expandvars(word))]
    while len(words) < 64 and (m := next((m for w in words if (m := BRACES.search(w))), None)):
        at = next(i for i, w in enumerate(words) if BRACES.search(w))
        words[at:at + 1] = [words[at][:m.start()] + one + words[at][m.end():] for one in m[1].split(",")]
    return [w for w in words if "\0" not in w]


def paths(word: str, cwd: Path) -> list[Path]:
    return [Path(os.path.realpath(cwd / w)) for w in spelled(word)]


def itself(argv: list[str]) -> list[str]:
    """`python3 -B tools/replace/replace.py file` → replace.py file: our own tool that writes a file."""
    at = next((i for i, w in enumerate(argv[:4]) if os.path.basename(w) == "replace.py"), 0)
    return argv[at:] if at and re.match(r"python|env$", os.path.basename(argv[0])) else argv


def writes_to(argv: list[str]) -> list[str]:
    """Paths a simple command writes: > file, and the arguments of WRITERS."""
    argv = itself(argv)
    out, args, into, _ = _parts(argv)
    name = os.path.basename(argv[0])
    if name in LAST_ONLY and not into:
        args = args[-1:]
    elif into and name != "mv":
        args = []
    return [p for p in out + into + args if p]


def _parts(argv: list[str]) -> tuple[list[str], list[str], list[str], bool]:
    """(files of redirects and of=…, other words of a writing command, folders given by -t, is it a writing command)."""
    out, args, into, name, skip = [], [], [], os.path.basename(argv[0]), False
    script = name == "sed"  # its first word is a script, unless -e or -f gave one
    for i, word in enumerate(argv):
        if skip:
            skip = False
            continue
        m = None if isinstance(word, Quoted) else re.match(r"[^>]*?>{1,2}([&|]?)(.*)$", word, re.S)
        if m:
            if not (m[1] == "&" and re.fullmatch(r"\d+-?|-", m[2])):  # 2>&1 copies a stream, it is not a file
                out.append(m[2] or (argv[i + 1] if i + 1 < len(argv) else ""))
            skip = not m[2]
        elif not i:  # the name of the command; `> file` alone has none
            continue
        elif name in ("cp", "mv", "ln", "install") and (t := re.fullmatch(r"(?:-[A-Za-z]*t|--target-directory)(?:=(.*))?", word)):
            into.append(t[1] or (argv[i + 1] if i + 1 < len(argv) else ""))
            skip = not t[1]
        elif name == "touch" and word in ("-r", "-t", "-d") or name == "replace.py" and word == "--times":
            skip = True
        elif name == "sed" and re.fullmatch(r"-[A-Za-z]*[ef]|--expression|--file", word):
            script, skip = False, True
        elif not word.startswith("-"):
            args.append(word)
        elif name == "sed" and word.startswith(("-e", "-f", "--expression=", "--file=")):
            script = False
    if name == "dd":
        return out + [a[3:] for a in args if a.startswith("of=")], [], [], True
    if name not in WRITERS or name == "sed" and not any(re.match(r"-[A-Za-z]*i|--in-place", a) for a in argv[1:]):
        return out, [], [], False
    args = [a for a in args if a]  # sed -i '' of macOS
    if name == "chmod":  # the mode is not a path; `-w` is a mode too
        args = [a for a in args if not re.fullmatch(r"[0-7]{3,4}|[ugoa]*[-+=][-+=ugoarwxXst,]*", a)]
    return out, args[1:] if script else args, into, True


def touched(argv: list[str], cwd: Path) -> list[tuple[Path, bool]]:
    """[(path, is it taken away with everything in it)] of a simple command. A folder one copies into or makes is not a file it writes: `folder/name` is."""
    argv = itself(argv)
    name = os.path.basename(argv[0])
    if name == "find" and ("-delete" in argv or any(w in ("-exec", "-execdir", "-ok") and os.path.basename(argv[i + 1]) in ("rm", "mv", "unlink") for i, w in enumerate(argv[:-1]))):
        roots = []
        for w in argv[1:]:
            if w.startswith(("-", "(", "!")):
                break
            roots.append(w)
        masks = [argv[i + 1] for i, w in enumerate(argv[:-1]) if w in ("-name", "-iname")]
        return [(p / masks[0] if masks else p, not masks) for r in roots or ["."] for p in paths(r, cwd)]
    files, args, into, writes = _parts(argv)
    out = [(p, False) for w in files if w for p in paths(w, cwd)]
    if not writes:
        return out
    if name == "mkdir":  # what is there stays as it is
        return out + [(p, False) for w in args for p in paths(w, cwd) if not p.is_dir() and not any(c in p.name for c in "*?[")]
    if name not in INTO:
        return out + [(p, name == "rm") for w in args for p in paths(w, cwd)]
    sources, targets = (args, into) if into else (args[:-1], args[-1:])
    if name == "mv":
        out += [(p, True) for w in sources for p in paths(w, cwd)]
    for word in targets:
        for path in paths(word, cwd):
            if any(a.startswith("--del") for a in argv):
                out.append((path, True))
            elif into or word.endswith("/") or path.is_dir():
                out += [(path / one, False) for w in sources for src in spelled(w) for one in inside(src, cwd, name)]
            else:
                out.append((path, False))
    return out


def inside(source: str, cwd: Path, name: str) -> list[str]:
    """The names a source has in the folder it is copied into; `dir/.` and, for rsync, `dir/` — everything it holds."""
    if os.path.basename(source.rstrip("/")) in (".", "") or name == "rsync" and source.endswith("/"):
        try:
            return os.listdir(cwd / source)
        except OSError:
            return []
    return [os.path.basename(source.rstrip("/"))]


def covers(mask: Path, folder: Path, deep: bool = False) -> bool:
    """Does this path, maybe with * in it, lie in the folder or name it? deep — or stand above it."""
    if not deep and "**" not in mask.parts and len(mask.parts) < len(folder.parts):
        return False
    for m, f in zip(mask.parts, folder.parts):
        if m == "**":
            return True
        if not (m == f or fnmatch.fnmatchcase(f, m)):
            return False
    return True


__all__ = ["REDIRECT", "covers", "operands", "paths", "spelled", "touched", "writes_to"]
