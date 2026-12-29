#!/usr/bin/env python3
"""PreToolUse(Read|Grep|Glob|Bash) hook — a researcher does not read what other agents wrote or were told.

Why: its opinion must be its own, and other people's chats and briefs are not its business. The sandbox of Codex closes these folders for its
researcher (agents.closed_folders); a Claude agent has no sandbox, so this hook looks at the call. Closed: briefs, reports, statuses, runs… of the
state folder and the recorded chats of the programs. Open: its own brief, status and report, the chat's own saved outputs, and what the
brief itself names by a full path (a plan to review). Catches slips, not intent: a script it runs may read anything here but the chats, which on a Mac
the system closes to its commands (tools/dispatch/reader_shell.py). Other roles pass.
"""
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402  puts tools/dispatch on the path
import agents  # noqa: E402
import closed_places  # noqa: E402
from touched import PATTERN, covers, spelled  # noqa: E402

DEEP = ("grep", "egrep", "rg", "ag", "rsync", "tar", "zip", "ditto")  # with a folder they read everything in it
HERE = ("rg", "ag")  # with no folder they read the one they stand in
NAMES = re.compile(r"--(?:include|exclude|exclude-dir|glob|iglob|type|regexp|color|colour)=")  # which names to look at, not where
SPOKEN = ("echo", "printf", ":")  # their words are text


def reads(argv: list, piped: bool) -> tuple[list, bool]:
    """(the words that name files, does a folder among them mean everything in it)."""
    name, flags = os.path.basename(argv[0]), [a for a in argv[1:] if a.startswith("-")]
    recursive = any(re.fullmatch(r"-[A-Za-z]*[rRa][A-Za-z]*|--recursive|--archive", f) for f in flags)
    fed = [w for i, w in enumerate(argv) if re.match(r"\d*<(?!<)", w) or i and re.fullmatch(r"\d*<", argv[i - 1])]
    if name in SPOKEN:
        return fed, False
    if name == "mkdir":
        return [], False
    if name == "ls" and not hooklib.operands(argv):
        return [".", *argv[1:]], False
    if name in ("cp", "rsync", "ditto") and not any(re.match(r"-[A-Za-z]*t|--target", f) for f in flags):
        argv = [argv[0], *flags, *hooklib.operands(argv)[:-1], *fed]  # the last one is where it writes: scope-guard's business
    if name in PATTERN:
        words = hooklib.operands(argv)
        here = not words and (name in HERE or name in ("grep", "egrep") and recursive)
        return [*(["."] if here else words), *fed, *(f for f in flags if "=" in f and not NAMES.match(f))], name in DEEP
    return argv[1:], name in DEEP or name == "cp" and recursive or name == "find" and (piped or any(f.startswith(("-exec", "-ok")) for f in flags))


def decide(data: dict) -> str | None:
    env, tool = os.environ, data.get("tool_name")
    if env.get("UML_ROLE") != "research" or tool not in ("Read", "Grep", "Glob", "Bash"):
        return None
    real = lambda p: Path(os.path.realpath(os.path.expanduser(os.path.expandvars(str(p)))))  # noqa: E731
    state = hooklib.state_dir(env)
    closed = [real(p) for p in (*agents.closed_folders(state), *closed_places.closed_files(state))]
    chat = {n for n in (data.get("session_id"), Path(data.get("transcript_path") or "").stem) if n}
    own = [env[k] for k in ("UML_BRIEF", "UML_STATUS", "UML_REPORT") if env.get(k)]
    if env.get("UML_BRIEF"):
        own += agents.named_in(Path(env["UML_BRIEF"]), state)
    if data.get("transcript_path"):  # long outputs are kept next to the chat, and the program itself says to read them there
        own.append(str(data["transcript_path"]).removesuffix(".jsonl"))
    run, mine = env.get("UML_RUN"), [real(state / n) for n in ("reports", "status", "plans")]  # reports/<run>-prices.md is its own too
    hub = env.get("UML_HUB")
    own = [real(p) for p in (*own, *([hub] if hub and real(hub) not in real(state).parents and real(hub) != real(state) else []))]  # its copy may lie in the state folder

    def shut(path: Path, deep: bool) -> bool:
        if any(path == o or o in path.parents for o in own) or run and path.name.startswith(run) and path.parent in mine:
            return False
        return closed_places.other_chat(path, chat) or any(covers(path, c, deep) for c in closed)

    inp, cwd = data.get("tool_input") or {}, Path(data.get("cwd") or os.getcwd())
    if tool == "Bash":
        calls = hooklib.bash_commands(hooklib.with_values(data))
        piped = "xargs" in str(inp.get("command"))
        words = [(w, at, deep) for argv, at in calls for found, deep in (reads(argv, piped),) for w in found]
    else:
        words = [(str(inp[k]), cwd, tool != "Read") for k in ("file_path", "path") if inp.get(k)]
        if tool != "Read" and not inp.get("path"):
            words.append((".", cwd, True))
        if tool == "Glob" and inp.get("pattern"):
            words.append((os.path.join(str(inp.get("path") or ""), str(inp["pattern"])), cwd, False))
    for word, at, deep in words:
        at = real(at)  # after `cd ../x`
        word = re.sub(r"^(?:--?[\w-]+=|\d*<)", "", word)
        if not word or word.startswith("-") or not re.search(r"[/~$]", word) and not any(at == c or c in at.parents or at in c.parents for c in closed):
            continue  # a plain word in the agent's own copy
        if any(shut(real(at / w), deep) for w in spelled(word)):
            return (f"{word[:200]}: a researcher does not read other agents' briefs, reports, statuses and chats: its opinion is its own. Open are its own files "
                    "and what the brief names by a full path. The task cannot be done without it — say so in the report, or needs_owner in the status")
    return None


if __name__ == "__main__":
    sys.exit(hooklib.run_hook("read-guard", decide))
