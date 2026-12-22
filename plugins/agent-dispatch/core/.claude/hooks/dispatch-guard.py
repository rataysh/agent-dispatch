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
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402

DROPS = re.compile(r"\bunset\b[^;&|\n]*\bUML_|\benv\b[^;&|\n]*?\s(?:-i|-|--ignore-environment|(?:-u|--unset)[ =]?UML_\w+)(?=\s)"
                   r"|(?<![\w$])UML_(?:ROLE|RUN|STATUS|BRIEF)=")
WRITERS = ("tee", "sed", "rm", "mv", "cp", "ln", "install", "touch", "chmod", "truncate", "dd", "rsync", "mkdir")
LAST_ONLY = ("cp", "ln", "install", "rsync")  # the last word is where they write


def writes_to(argv: list[str]) -> list[str]:
    """Paths a simple command writes: > file, and the arguments of WRITERS."""
    out, args = [], []
    for i, word in enumerate(argv):
        m = re.match(r"[\d&]*>{1,2}[&|]?(.*)$", word)
        if m:
            out += [m[1] or (argv[i + 1] if i + 1 < len(argv) else "")]
        elif not word.startswith("-"):
            args.append(word.removeprefix("of="))
    name = os.path.basename(argv[0])
    if name in WRITERS and not (name == "sed" and not any(a.startswith(("-i", "--in-place")) for a in argv)):
        out += args[-1:] if name in LAST_ONLY else args[1:]
    return [p for p in out if p]


def decide(data: dict) -> str | None:
    if os.environ.get("UML_ROLE") not in hooklib.AGENT_ROLES or data.get("tool_name") != "Bash":
        return None
    calls = hooklib.bash_commands(hooklib.with_values(data))
    text = hooklib.strip_heredocs((data.get("tool_input") or {}).get("command") or "")
    if any(os.path.basename(w) == "dispatch" for argv, _ in calls for w in argv[:3]) and DROPS.search(text):
        return "an agent must not pose as the dispatcher: the variables of the run (UML_…) stay. Need a word of the owner or the dispatcher — needs_owner in the status"
    for argv, cwd in calls:
        for word in writes_to(argv):
            path = Path(os.path.realpath(cwd / os.path.expanduser(os.path.expandvars(word))))
            if part := hooklib.protected(path, data):
                return hooklib.NOT_YOURS.format(part)
    return None


if __name__ == "__main__":
    sys.exit(hooklib.run_hook("dispatch-guard", decide))
