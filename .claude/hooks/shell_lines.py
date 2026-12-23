"""Splits a Bash line into the commands it runs, for the guards. Catches ordinary spellings, not every trick of the shell. Not a hook itself."""
from __future__ import annotations  # an old Python must load the file: hooklib then says that it is old

import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wrappers import folder_of, inside, manager_of, MANAGERS, RUNNERS  # noqa: E402

# ---------------------------------------------------------------- shell commands

HEREDOC = re.compile(r"(?<!<)<<(?!<)-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
SHELLS = ("sh", "bash", "zsh", "dash")
ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
PREFIXES = ("{", "}", "!", "if", "then", "else", "elif", "while", "until", "do", "time", "nohup", "command", "exec",
            "builtin", "sudo", "env", "nice")


def strip_heredocs(cmd: str) -> str:
    """Drop heredoc bodies (text, not commands); a body fed to a shell is kept."""
    out, lines, i = [], cmd.split("\n"), 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        for m in HEREDOC.finditer(line):
            before = _unwrap(re.split(r"[;&|(]", line[: m.start()])[-1].split())
            keep = bool(before) and os.path.basename(before[0]) in SHELLS
            while i < len(lines) and lines[i].strip() != m.group(2):
                if keep:
                    out.append(lines[i])
                i += 1
            i += 1
    return "\n".join(out)


def _subshells(text: str) -> list[str]:
    """Bodies of $(…) and `…` inside a double-quoted string."""
    found, i = [], 0
    while (i := text.find("$(", i)) != -1:
        depth, j = 1, i + 2
        while j < len(text) and depth:
            depth += {"(": 1, ")": -1}.get(text[j], 0)
            j += 1
        found.append(text[i + 2: j - 1 if depth == 0 else j])
        i = j
    return found + re.findall(r"`([^`]*)`", text)


MAX_DEPTH = 8
CUT = "\0cut"  # stands where the next command runs whatever became of the previous one


def _scan(cmd: str) -> tuple[list[list[str]], list[str]]:
    """(simple commands as word lists with [CUT] wherever they are not joined by &&, bodies of nested substitutions)."""
    cmds, words, cur, nested, i = [], [], None, [], 0
    while i < len(cmd):
        ch = cmd[i]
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
            nested += _subshells(part)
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
        redirect = ch == "&" and (cmd[i - 1: i] == ">" or cmd[i + 1: i + 2] == ">")
        if ch in " \t\r" or (ch in ";&|()\n`" and not redirect):
            if cur is not None:
                words.append(cur)
                cur = None
            if ch not in " \t\r":
                if words:
                    cmds.append(words)
                    words = []
                if not (ch == "&" and "&" in (cmd[i - 1: i], cmd[i + 1: i + 2])) and not (ch == "\n" and cmd[:i].rstrip().endswith("&&")):
                    cmds.append([CUT])
            i += 1
            continue
        cur = (cur or "") + ch
        i += 1
    if cur is not None:
        words.append(cur)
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


def commands(cmd: str, cwd: str | Path = ".") -> list[tuple[list[str], Path]]:
    """Every simple command of a Bash line as (argv, working folder); `cd`, `sh -c`, `$(…)` are followed, wrappers (npx -c, find -exec…) are opened."""
    return [c for c in linked(cmd, cwd) if c[0] != [CUT]]


def _run(words: list[str], here: Path, depth: int, seen: set) -> list[tuple[list[str], Path]]:
    """One simple command and everything it starts itself. seen: npx --a npx --b … reads the same words many ways, each reading is opened once."""
    argv, out = _unwrap(words), []
    if not argv or depth > MAX_DEPTH or (key := (tuple(argv), here, depth)) in seen:
        return out
    seen.add(key)
    name = os.path.basename(argv[0])
    if name in SHELLS:
        flag = next((i for i, a in enumerate(argv[1:], 1) if re.fullmatch(r"-[a-z]*c", a)), None)
        if flag and flag + 1 < len(argv):
            out += linked(argv[flag + 1], here, depth + 1)
        else:
            out.append((argv, here))
        for i, word in enumerate(argv):  # bash <<< 'command'
            if word.startswith("<<<"):
                out += linked(word[3:] or " ".join(argv[i + 1:i + 2]), here, depth + 1)
        return out
    if name == "eval":
        return linked(" ".join(argv[1:]), here, depth + 1)
    if name != "xargs":  # xargs is only a prefix, its redirects belong to the command
        out.append((argv, here))
        argv = no_redirects(argv) or argv
    started, lines = inside(argv)
    where = folder_of(argv, here)
    for inner in started:
        out += _run(inner, where, depth + 1, seen)
    for line in lines:
        out += linked(line, where, depth + 1)
    if (started or lines) and manager_of(argv[0]) not in (*MANAGERS, *RUNNERS):
        out.append(([CUT], here))  # find, script and others may end well whatever became of the command
    return out


def linked(cmd: str, cwd: str | Path = ".", depth: int = 0) -> list[tuple[list[str], Path]]:
    """commands() with ([CUT], folder) between those that `&&` does not join."""
    out, here = [], Path(cwd)
    before = here
    if depth > MAX_DEPTH:
        return out
    simple, nested = _scan(strip_heredocs(cmd))
    for body in nested:
        out += [*linked(body, here, depth + 1), ([CUT], here)]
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
            out += _run(argv, here, depth, set())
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
