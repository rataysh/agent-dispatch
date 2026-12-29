#!/usr/bin/env python3
"""PreToolUse(Bash) hook — a launched agent does not pass for the dispatcher.

Why: `dispatch` tells an agent from the dispatcher by the variables of its launch, and the owner's "go" is a line in
``$UML_STATE/runs/<run>.json``. Denied to agents (UML_ROLE):
- ``dispatch`` in a command that drops or rewrites the variables of the launch (``env -u UML_ROLE``, ``unset``, ``UML_ROLE=``, ``env -i``);
- writing into hooklib.PROTECTED of ``$UML_STATE``: runs, consents, settings, the independent check (only a subagent writes that).
Catches slips, not intent: an agent runs with the rights of the user. The real border is a protected main on the server.
"""
import os
from pathlib import Path
import re
import shlex
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402

DROPS = re.compile(r"\bunset\b[^;&|\n]*\bUML_|\benv\b[^;&|\n]*?\s(?:-i|-|--ignore-environment|(?:-u|--unset)[ =]?UML_\w+)(?=\s)"
                   r"|(?<![\w$])UML_(?:ROLE|RUN|STATUS|BRIEF)=")

PIECE = re.compile(r"""'[^']*'|"(?:\\.|[^"\\])*"|\\.|(?<![^\s;&|(])\#[^\n]*|\d*>&\d?|&>|&&|\|\||\|&?|[;&()\n]|[^'"\\;&|()\n#>]+|.""", re.S)
LISTS = ("ls", "find", "echo", "printf")  # what they print is taken away by xargs rm
REMOVERS = ("rm", "mv", "unlink", "rmdir")


def pipelines(text: str) -> list[list[str]]:
    """`ls a | xargs rm; b` → [["ls a", "xargs rm"], ["b"]]; quotes, comments and a line break after | in mind."""
    out = [[""]]
    for piece in PIECE.findall(text.replace("\\\n", " ").replace("$(", "; ")):
        if piece in ("|", "|&"):
            out[-1].append("")
        elif piece in ("(", ")"):
            out[-1][-1] += " "  # (cd a && ls) | xargs rm
        elif piece in (";", "&", "&&", "||") or piece == "\n" and out[-1][-1].strip():
            out.append([""])
        elif not piece.startswith("#"):
            out[-1][-1] += piece
    return out


def shell_words(text: str) -> list[str]:
    try:
        return shlex.split(text)
    except ValueError:
        return []


def fed_to_rm(text: str, cwd: str) -> list[list[str]]:
    """The commands whose list xargs gives to rm."""
    out = []
    for stages in pipelines(text):
        for i, stage in enumerate(stages):
            if "xargs" not in stage:
                continue
            argv, words = [a for a, _ in hooklib.commands(stage, cwd, scripts=False)], shell_words(stage)
            if words and (os.path.basename(words[0]) == "eval" or "-c" in words and "xargs" not in words[:words.index("-c")]):  # sh -c 'ls | xargs rm'
                out += fed_to_rm(" ".join(words[1:]) if "-c" not in words else words[words.index("-c") + 1], cwd)
                continue
            if "{}" in stage:
                argv = [a for a in argv if any("{}" in w for w in a[1:])]  # xargs -I{} sh -c 'cat {} > x; rm x'
            if any(os.path.basename(a[0]) in REMOVERS and not any(re.search(r"[^{]\{\}|\{\}/", w) for w in a[1:]) for a in argv) and not any("basename" in s for s in stages[:i]):
                out += [a for s in stages[:i] for a, _ in hooklib.commands(s, cwd, scripts=False)]
    return out


def decide(data: dict) -> str | None:
    if os.environ.get("UML_ROLE") not in hooklib.AGENT_ROLES or data.get("tool_name") != "Bash":
        return None
    data = hooklib.with_values(data)
    calls = hooklib.bash_commands(data)
    text = hooklib.strip_heredocs((data.get("tool_input") or {}).get("command") or "")
    if DROPS.search(text) and any(os.path.basename(w) == "dispatch" for argv, _ in hooklib.bash_commands(data, scripts=False) for w in argv[:3]):
        return "an agent must not pose as the dispatcher: the variables of the run (UML_…) stay. Need a word of the owner or the dispatcher — needs_owner in the status"
    fed = fed_to_rm(text, data.get("cwd") or os.getcwd()) if "xargs" in text else []
    for argv, cwd in calls:
        if argv in fed and (name := os.path.basename(argv[0])) in LISTS:
            argv = [*argv, "-delete"] if name == "find" else ["rm", *(hooklib.operands(argv) or ["."])]
        if part := hooklib.closed_write(argv, cwd, data):
            return hooklib.not_yours(part)
    return None


if __name__ == "__main__":
    sys.exit(hooklib.run_hook("dispatch-guard", decide))
