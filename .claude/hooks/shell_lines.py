"""Splits a Bash line into the commands it runs, for the guards. Catches ordinary spellings, not every trick of the shell. Not a hook itself."""
from __future__ import annotations  # an old Python must load the file: hooklib then says that it is old

import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from code_lines import in_code, of_script  # noqa: E402
import heredocs  # noqa: E402
from heredocs import HEREDOC, SHELLS, end_of_quote, subshells  # noqa: E402,F401  hooklib takes them from here
from scripts_run import place, script_of, targets  # noqa: E402
from wrappers import folder_of, inside, manager_of, MANAGERS, of_uv, RUNNERS, UV  # noqa: E402

# ---------------------------------------------------------------- shell commands

ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
PREFIXES = ("{", "}", "!", "if", "then", "else", "elif", "while", "until", "do", "time", "nohup", "command", "exec",
            "builtin", "sudo", "env", "nice")


def strip_heredocs(cmd: str) -> str:
    """Drop heredoc bodies (text, not commands); a body fed to a shell is kept."""
    return heredocs.strip(cmd, _fed)


MAX_DEPTH, MOST_SCRIPTS = 8, 60


class Quoted(str):
    """A word whose > stood in quotes: text, not a redirect (grep '>' a.txt)."""


CUT = "\0cut"  # stands where the next command runs whatever became of the previous one


def _scan(cmd: str) -> tuple[list[list[str]], list[str]]:
    """(simple commands as word lists with [CUT] wherever they are not joined by &&, bodies of nested substitutions)."""
    cmds, words, cur, nested, i, bare = [], [], None, [], 0, False  # bare: the word has a > outside quotes
    word = lambda: cur if bare or ">" not in cur else Quoted(cur)  # noqa: E731
    while i < len(cmd):
        ch = cmd[i]
        if cmd.startswith("$'", i):  # $'it\\'s': a backslash hides the quote
            j = end_of_quote(cmd, i)
            cur, i = (cur or "") + re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m[1], m[1]), cmd[i + 2: j - 1], flags=re.S), j
            continue
        if ch == "'":
            j = cmd.find("'", i + 1)
            j = len(cmd) if j == -1 else j
            cur, i = (cur or "") + cmd[i + 1: j], j + 1
            continue
        if ch == '"':
            j, part = i + 1, ""
            while j < len(cmd) and cmd[j] != '"':
                if cmd[j] == "\\" and j + 1 < len(cmd):
                    j += 1
                part += cmd[j]
                j += 1
            nested += subshells(part)
            cur, i = (cur or "") + part, j + 1
            continue
        if ch == "\\":
            if cmd[i + 1: i + 2] != "\n":
                cur = (cur or "") + cmd[i + 1: i + 2]
            i += 2
            continue
        if ch == "#" and cur is None:
            j = cmd.find("\n", i)
            i = len(cmd) if j == -1 else j
            continue
        redirect = (ch == "&" and (cmd[i - 1: i] == ">" or cmd[i + 1: i + 2] == ">")) or (ch == "|" and bare and cur.endswith(">"))
        if ch in " \t\r" or (ch in ";&|()\n`" and not redirect):
            if cur is not None:
                words.append(word())
                cur, bare = None, False
            if ch not in " \t\r":
                if words:
                    cmds.append(words)
                    words = []
                if not (ch == "&" and "&" in (cmd[i - 1: i], cmd[i + 1: i + 2])) and not (ch == "\n" and cmd[:i].rstrip().endswith("&&")):
                    cmds.append([CUT])
            i += 1
            continue
        cur, bare = (cur or "") + ch, bare or ch == ">"
        i += 1
    if cur is not None:
        words.append(word())
    if words:
        cmds.append(words)
    return cmds, nested


VALUED = {"nice": ("-n", "--adjustment"), "caffeinate": ("-t", "-w"), "env": ("-u", "-C", "-S"), "sudo": ("-u", "-g"), "stdbuf": ("-i", "-o", "-e"),
          "time": ("-f", "-o")}


def _unwrap(words: list[str]) -> list[str]:
    """Drop `VAR=x`, env, sudo, timeout 60, then… in front of the real command."""
    words = list(words)
    while words:
        name = os.path.basename(words[0])
        if ASSIGN.match(words[0]) or words[0] in PREFIXES or name in PREFIXES or name in VALUED:
            words.pop(0)
            while name in VALUED and words and words[0].startswith("-"):
                if words.pop(0) in VALUED[name] and words:
                    words.pop(0)
        elif name in ("timeout", "gtimeout"):
            words.pop(0)
            while words and (words[0].startswith("-") or re.fullmatch(r"\d+[smh]?", words[0])):
                if words.pop(0) in ("-s", "--signal", "-k", "--kill-after") and words:
                    words.pop(0)
        else:
            break
    return words


def _fed(words: list[str]) -> list[str]:
    """The program a here-document is given to, behind uv run too."""
    argv = _unwrap(words)
    readings = [_unwrap(r) for r in of_uv(argv)] if argv and os.path.basename(argv[0]) in UV else []
    return next(filter(heredocs.runs, readings), argv)


def commands(cmd: str, cwd: str | Path = ".", scripts: bool = True) -> list[tuple[list[str], Path]]:
    """Every simple command of a Bash line as (argv, working folder); `cd`, `sh -c`, `$(…)` are followed, wrappers (npx -c, find -exec…) are opened,
    and so are scripts of the same line and of a temporary folder, unless scripts=False."""
    return [c for c in linked(cmd, cwd, made={} if scripts else None) if c[0] != [CUT]]


def _script(argv: list[str], here: Path, depth: int, made: dict | None) -> list[tuple[list[str], Path]]:
    """What a script does that this line runs, if its text is at hand."""
    out = []
    if made is None or not (found := script_of(argv, here, made)):
        return out
    kind, texts, args = found
    opened = made.setdefault("\0", [])
    for text in texts:
        if (key := (kind, text, str(here), *(args if kind != "shell" else ()))) in opened or len(opened) > MOST_SCRIPTS:
            continue  # once is enough: a script may run itself
        opened.append(key)
        started, lines = ([], [text]) if kind == "shell" else of_script(kind, text, no_redirects(args))
        for inner in started:
            out += _run(inner, here, depth + 1, set(), made)
        for line in lines:
            out += linked(line, here, depth + 1, made)
    return out


def _run(words: list[str], here: Path, depth: int, seen: set, made: dict | None = None) -> list[tuple[list[str], Path]]:
    """One simple command and everything it starts itself. seen: npx --a npx --b … reads the same words many ways, each reading is opened once."""
    argv, out = _unwrap(words), []
    if not argv or depth > MAX_DEPTH or (key := (tuple(argv), here, depth)) in seen:
        return out
    seen.add(key)
    name = os.path.basename(argv[0])
    if name in SHELLS:
        flag = next((i for i, a in enumerate(argv[1:], 1) if re.fullmatch(r"-[a-z]*c", a)), None)
        if flag and flag + 1 < len(argv):
            out += linked(argv[flag + 1], here, depth + 1, made)
            if any(">" in w and not isinstance(w, Quoted) for w in argv[flag + 2:]):  # sh -c '…' > file: the file is written by the outer one
                out.append(([":", *argv[flag + 2:]], here))
        else:
            out += [(argv, here), *_script(argv, here, depth, made)]
        for i, word in enumerate(argv):  # bash <<< 'command'
            if word.startswith("<<<"):
                out += linked(word[3:] or " ".join(argv[i + 1:i + 2]), here, depth + 1, made)
        return out
    if name == "eval":
        return linked(" ".join(argv[1:]), here, depth + 1, made)
    if name not in ("xargs", *UV) or not inside(argv)[0]:  # these are only a prefix, their redirects belong to the command
        out.append((argv, here))
        argv = no_redirects(argv) or argv
        out += _script(argv, here, depth, made)
    started, lines = inside(argv)
    coded, coded_lines = in_code(name, argv)
    runs = bool(started or lines or coded_lines or any(w[0] not in (":", "rm") for w in coded))
    started, lines = [*started, *coded], [*lines, *coded_lines]
    where = folder_of(argv, here)
    for inner in started:
        out += _run(inner, where, depth + 1, seen, made)
    for line in lines:
        out += linked(line, where, depth + 1, made)
    if runs and manager_of(argv[0]) not in (*MANAGERS, *RUNNERS, *UV):
        out.append(([CUT], here))  # find, script and others may end well whatever became of the command
    return out


def linked(cmd: str, cwd: str | Path = ".", depth: int = 0, made: dict | None = None) -> list[tuple[list[str], Path]]:
    """commands() with ([CUT], folder) between those that `&&` does not join. made: path → texts of the scripts written so far; None — scripts are not opened."""
    out, here = [], Path(cwd)
    before = here
    if depth > MAX_DEPTH:
        return out
    files: dict[str, list[str]] = {}
    simple, nested = _scan(heredocs.strip(cmd, _fed, programs=True, files=files))
    for body in nested:
        out += [*linked(body, here, depth + 1, made), ([CUT], here)]
    for words in simple:
        argv = _unwrap(words)
        if not argv:
            continue
        name = os.path.basename(argv[0])
        if name in ("cd", "pushd") and len(argv) > 1:
            to = os.path.expanduser(os.path.expandvars(argv[1]))
            if to in ("-", "~-"):
                here, before = before, here
            elif not to.startswith("~"):  # ~nosuch: cd fails, the folder stays
                here, before = here / to, here
        else:
            for word in targets(argv) if made is not None else ():
                if word in files:
                    made[place(word, here)] = files[word]
                elif name in ("echo", "printf"):  # echo '…' > a.sh
                    made.setdefault(place(word, here), []).append(" ".join(no_redirects(argv)[1:]).replace("\\n", "\n"))
            out += _run(argv, here, depth, set(), made)
    return out


REDIRECT = re.compile(r"[\d&]*(?:>{1,2}|<{1,3})&?\|?")


def no_redirects(args: list[str]) -> list[str]:
    """Words of a command without 2>&1, > file, <<<text."""
    out, skip = [], False
    for a in args:
        m = None if skip else REDIRECT.match(a)
        if not skip and not m:
            out.append(a)
        skip = bool(m) and m.end() == len(a)
    return out
