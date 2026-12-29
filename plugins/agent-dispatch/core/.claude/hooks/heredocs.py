"""Here-documents of a Bash line, for shell_lines.py: a body is text and goes away, unless a shell or an interpreter runs it. Not a hook itself.

One pass with the quotes in mind: `1 << name` inside a program or an arithmetic expression is no here-document, and what follows it is still read."""
from __future__ import annotations

import os
from pathlib import Path
import re
import shlex
import sys
from typing import Callable

HEREDOC = re.compile(r"(?<!<)<<(?!<)-?[ \t]*(?:(['\"])([^'\"\n]+)\1|\\?([A-Za-z_][\w.-]*))")
SHELLS = ("sh", "bash", "zsh", "dash")
WORDS = r"""((?:'[^'\n]*'|"[^"\n]*"|\\.|\d*>&\d|[^;&|()\n'"\\])+)"""
REST, PIPE = re.compile(WORDS), re.compile(r"[ \t]*\|&?[ \t]*" + WORDS)
VALUED = ("-W", "-X", "-r", "--require", "--import")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from scripts_run import targets  # noqa: E402


def flag_of(words: list[str]) -> str | None:
    """-c or -e: python3 or node takes its program from the input; its own script or code — the input is only data."""
    name = os.path.basename(words[0]) if words else ""
    flag = "-c" if re.fullmatch(r"python[\d.]*", name) else "-e" if name == "node" else None
    skip = False
    for i, w in enumerate(words[1:], 1):
        if skip or re.match(r"\d*[<>]", w):
            skip = not skip and bool(re.fullmatch(r"\d*[<>]+", w))
        elif w == "-":
            return flag
        elif w in VALUED:
            skip = True
        elif not w.startswith("-") or re.fullmatch(r"-[A-Za-z]*[cempr]|--(?:eval|print)(?:=.*)?", w):
            return None
    return flag


def split(text: str) -> list[str]:
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()


def subshells(text: str) -> list[str]:
    """Bodies of $(…) and `…` inside a double-quoted string. A bracket in quotes closes nothing."""
    found, i = [], 0
    while (i := text.find("$(", i)) != -1:
        depth, j = 1, i + 2
        while j < len(text) and depth:
            if text[j] == "\\":
                j += 1
            elif text[j] in "'\"" and (end := text.find(text[j], j + 1)) != -1:
                j = end
            else:
                depth += {"(": 1, ")": -1}.get(text[j], 0)
            j += 1
        found.append(text[i + 2: j - 1 if depth == 0 else j])
        i = j
    return found + re.findall(r"`([^`]*)`", text)


def end_of_quote(cmd: str, i: int) -> int:
    """Where $'…' that begins at i is over: a backslash hides the next character."""
    j = i + 2
    while j < len(cmd) and cmd[j] != "'":
        j += 2 if cmd[j] == "\\" else 1
    return min(j + 1, len(cmd))


def runs(words: list[str]) -> bool:
    """A shell or an interpreter that takes its program from the input."""
    return bool(words) and (os.path.basename(words[0]) in SHELLS or flag_of(words) is not None)


class Reader:
    def __init__(self, cmd: str, unwrap: Callable, programs: bool, files: dict | None = None):
        self.files = {} if files is None else files  # name → the texts `cat > name <<E` puts there
        self.cmd, self.unwrap, self.programs = cmd, unwrap, programs
        self.out, self.stack, self.waiting = [], [], []  # stack: the open quotes and brackets; waiting: here-documents whose bodies come after this line
        self.begin = 0  # where in `out` the simple command of now begins

    def words(self, text: str) -> list[str]:
        return self.unwrap(split(text))

    def quoted(self, body: str) -> str:
        """The program as one word, also inside "$(…)"."""
        text = shlex.quote(body)
        for _ in range(self.stack.count('"')):
            text = text.replace("\\", "\\\\").replace('"', '\\"')
        return text

    def bodies(self, i: int) -> int:
        """At the end of a line: takes the bodies out of the text; returns where reading goes on."""
        for end, at, before, piped, live, after, fed in self.waiting:
            lines, k, closed = [], i, False
            while k < len(self.cmd):
                stop = self.cmd.find("\n", k)
                stop = len(self.cmd) if stop < 0 else stop
                line, k = self.cmd[k:stop], stop + 1
                if closed := line.strip() == end:
                    break
                lines.append(line)
            i, body = min(k, len(self.cmd) + 1), "\n".join(lines)
            for name in [*targets([*before, *after]), *(t for words in fed for t in targets(words))]:
                self.files.setdefault(name, []).append(body)
            if live and not runs(before):  # without quotes round the word the shell itself runs $(…) in the body
                self.out += [strip(one, self.unwrap, self.programs) + "\n" for one in subshells(re.sub(r"\\.", "", body, flags=re.S))]
            for words, own in ((before, True), (piped, False)):
                name = os.path.basename(words[0]) if words else ""
                if name in SHELLS and not (len(words) > 1 and any(re.fullmatch(r"-[a-z]*c", w) for w in words)):
                    self.out.append(strip(body, self.unwrap, self.programs) + "\n")
                elif self.programs and (flag := flag_of(words)):
                    if own:
                        self.out[at] = f"{flag} {self.quoted(body)}"
                    else:
                        self.out.append(f"{name} {flag} {self.quoted(body)}\n")
        self.waiting = []
        return i

    def read(self) -> str:
        cmd, i, stack = self.cmd, 0, self.stack
        while i < len(cmd):
            ch, top = cmd[i], stack[-1] if stack else ""
            if ch == "\\":
                self.out.append(cmd[i:i + 2])
                i += 2
                continue
            if top == '"':
                if ch == '"':
                    stack.pop()
                elif cmd.startswith("$((", i):
                    stack.append("((")
                    self.out.append("$(")
                    i += 2
                elif cmd.startswith("$(", i):
                    stack.append("(")
                    self.out.append("$")
                    i += 1
                    self.begin = len(self.out) + 1
                elif ch == "`":
                    stack.append("`")
                    self.begin = len(self.out) + 1
                self.out.append(cmd[i])
                i += 1
                continue
            if top == "((":
                if cmd.startswith("))", i):
                    stack.pop()
                    self.out.append(")")
                    i += 1
                elif ch == "(":
                    stack.append("((*")
                self.out.append(cmd[i])
                i += 1
                continue
            if top == "((*":  # a bracket inside the expression
                stack.pop() if ch == ")" else stack.append("((*") if ch == "(" else None
                self.out.append(ch)
                i += 1
                continue
            if cmd.startswith("$'", i):
                j = end_of_quote(cmd, i)
                self.out.append(cmd[i:j])
                i = j
                continue
            if ch == "'":
                j = cmd.find("'", i + 1)
                j = len(cmd) if j < 0 else j + 1
                self.out.append(cmd[i:j])
                i = j
                continue
            if ch == "#" and (not i or cmd[i - 1] in " \t\n;&|("):
                j = cmd.find("\n", i)
                j = len(cmd) if j < 0 else j
                self.out.append(cmd[i:j])
                i = j
                continue
            if ch == "\n" and self.waiting:
                self.out.append("\n")
                i = self.bodies(i + 1)
                self.begin = len(self.out)
                continue
            if m := HEREDOC.match(cmd, i):
                before, rest, fed = self.words("".join(self.out[self.begin:])), REST.match(cmd, m.end()), []
                if rest and not before:  # <<E bash
                    fed.append(self.words(rest[1]))
                at = rest.end() if rest else m.end()
                while stage := PIPE.match(cmd, at):  # <<E | tee f | sh
                    fed.append(self.words(stage[1]))
                    at = stage.end()
                self.waiting.append((m[2] or m[3], len(self.out), before, next(filter(runs, fed), []), not m[2] and "\\" not in m[0], split(rest[1]) if rest else [], fed))
                self.out.append(m[0])
                i = m.end()
                continue
            if cmd.startswith("((", i):
                stack.append("((")
                self.out.append("(")
                i += 1
            elif ch == "(":
                stack.append("(")
            elif ch == ")" and top == "(":
                stack.pop()
            elif ch == "`":
                stack.pop() if top == "`" else stack.append("`")
            elif ch == '"':
                stack.append('"')
            self.out.append(cmd[i])
            i += 1
            if ch in ";|(\n`" or ch == "&" and cmd[i - 2:i - 1] != ">" and cmd[i:i + 1] != ">":
                self.begin = len(self.out)
        return "".join(self.out)


def strip(cmd: str, unwrap: Callable, programs: bool = False, files: dict | None = None) -> str:
    """The line without the bodies; what a shell runs stays, and with `programs` python3 - <<'E' … E becomes python3 - -c '…'."""
    return Reader(cmd, unwrap, programs, files).read() if "<<" in cmd else cmd
