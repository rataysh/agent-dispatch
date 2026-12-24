#!/usr/bin/env python3
"""PreToolUse hook — the dispatcher hands a task over instead of doing it while the person waits.

Why: the ban on editing projects was held by a hook, the ban on looking into things was only a line of the skill. So the dispatcher first
searched, read and wrote documents for minutes, and the agent started last: the person waited and the dispatcher's context filled up.

For one message of the person (or one wake) the dispatcher has LIMIT looks of its own; the next one is refused with the way on. Looks are counted,
not calls: every file and every command of a line is one, whatever `dispatch` command it is joined to.
Not counted: `dispatch`, git's state and commits, cards, backlogs, the person's rules, reports and statuses, files in the temporary folder
(the task file). Refused at once: a subagent (only `dispatch start` gives an agent the person can see), a watcher started by hand,
writing the state `dispatch` keeps, deleting a run's copy.
Its subagents (``agent_id``), launched agents (UML_ROLE) and ordinary chats pass. A chat whose record does not tell one message from another is not counted.
Catches slips, not intent: a script is one look however much it reads.
"""
import fcntl
import glob
import os
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402

LIMIT = 2
COUNT = "own-work"  # in the state folder: a line per look, each is the id of the message it was made for
HAND_OVER = ("this is work already, and the person waits: {} looks of your own since the last message and {} more in this call, {} at most (a file or a command is a look). Hand it over now: `dispatch request \"<their words>\"`, then "
             "`dispatch start --project <project> --title \"<short>\" --task-file <file> --role lead --request <N>` (a study — `--role research`; the project has an agent — "
             "`dispatch send <run>`). In the task: the person's words and what you have already seen; the rest the agent finds itself. Then answer in one or two lines")
NO_SUBAGENT = ("the dispatcher has no subagents: the person does not see them, and you wait for them. An agent is `dispatch start --project <project> --title \"<short>\" "
               "--task-file <file> --role lead` (a study — `--role research`)")
NO_WATCH = "the watcher starts by itself after the turn: do not start it by hand. End the turn"
NOT_BY_HAND = "{} in the state folder is written only by `dispatch`, not by hand: use its command (`dispatch --help`); the appointment is given by the person's own words"
NO_DELETING = "do not delete a run's copy by hand: `dispatch stop <run>` removes it, and `dispatch recover` says why one stays"
MESSAGE = re.compile(rb'"(?:promptId|turn_id)": ?"([\w-]+)"')  # Claude Code, Codex; inside a text the quotes would be escaped
TAIL = 4_000_000

EDITS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
SILENT = {"dispatch", "mktemp", "wait", "[[", "echo", "printf", "date", "true", "false", ":", "test", "[", "sleep", "export", "set", "setopt", "for", "break", "done", "fi", "exit", "pwd"}
READERS = {"cat", "head", "tail", "sed", "grep", "egrep", "rg", "awk", "cut", "sort", "uniq", "wc", "tr", "jq", "ls", "tee", "mkdir", "touch", "cp", "mv", "rm", "stat", "realpath", "basename", "dirname"}
PATTERN = {"grep", "egrep", "rg", "sed", "awk", "jq"}  # the first word is what to look for, not a file
VALUES = {"cut": ("-d", "-f", "-c", "-b"), "sort": ("-k", "-t"), "head": ("-n", "-c"), "tail": ("-n", "-c"), "grep": ("-A", "-B", "-C", "-m"), "egrep": ("-A", "-B", "-C", "-m"), "rg": ("-A", "-B", "-C", "-m", "-g", "-t")}
GIT = {"status", "log", "add", "commit", "push", "pull", "fetch", "merge-base", "rev-parse", "remote"}
BRIEF = {"--stat", "--shortstat", "--name-only", "--name-status"}
CONTENT = re.compile(r"-[pGSLU].*|--unified.*|--patch.*|-u|--full-diff")  # with these `git log` shows the code itself
APP = ("mcp__ccd_turn__", "mcp__ccd_view__")  # the Claude app itself: the plan of the turn, a pane shown to the person
VAR = re.compile(r"\$\{?([A-Za-z_]\w*)\}?")
BOARD = "page/artifact.html"  # the copy of the board `dispatch page` makes for claude.ai: publishing it is dispatching
STATE = {"reports", "status", "briefs", "plans", "validation", "problems", "runs"}
CARDS = re.compile(r"/(?:PROJECT\.md|repos\.json|docs/backlog\.md|skills/dispatch/SKILL\.md|tools/dispatch/(?:README|CONTRACT|TAILSCALE)\.md)$")
MINE = re.compile(r"(?:rules|CLAUDE|README|projects/README)\.md|hub(?:-settings)?\.json|(?:words|places|projects/[^/]+|work/problems)/[^/]+")


def under(path: Path, folder) -> str | None:
    folder = Path(os.path.realpath(folder))
    return path.relative_to(folder).as_posix() if folder in (path, *path.parents) else None


def homes() -> list:
    """The person's own folder and the workshop itself."""
    import engine
    return [p for p in ((engine.info(hooklib.HUB) or {}).get("home"), hooklib.HUB) if p]


def free(path: Path) -> bool:
    """The dispatcher's own papers."""
    path = Path(os.path.realpath(path))
    if CARDS.search(str(path)) or str(path) == "/dev/null":
        return True
    state = under(path, hooklib.state_dir())
    if state is not None and (state.split("/")[0] in STATE or state == BOARD or "/" not in state and state != "." and not path.is_dir()):
        return True
    if any(MINE.fullmatch(rel) for home in homes() if (rel := under(path, home))):
        return True
    return any(under(path, tmp) is not None for tmp in (tempfile.gettempdir(), "/tmp"))


def named(word: str, cwd: Path) -> list:
    """The files and folders this word of a command names; [] — none: a pattern, a script of sed."""
    at = str(cwd / os.path.expanduser(os.path.expandvars(word)))
    try:
        if "/" in word or re.search(r"[*?]", word):
            if several := re.search(r"\{([^{}]*,[^{}]*)\}", at):
                return [p for one in several[1].split(",") for p in named(at[:several.start()] + one + at[several.end():], cwd)]
            if re.search(r"[*?\[]", at) and (found := glob.glob(at)):
                return [Path(p) for p in found]
        return [Path(at)] if os.path.exists(at) else []
    except (OSError, ValueError):
        return []


def read_by(argv: list, args: list, cwd: Path, loops: dict) -> list:
    """What a reading command takes: its files, `< file`, the words of the loop it stands in; None — a name only the shell knows."""
    fed = [w.lstrip("<") or next(iter(argv[i + 1:]), "") for i, w in enumerate(argv) if re.fullmatch(r"<[^<(]*", w)]
    program, words, skip = os.path.basename(argv[0]), [], False
    for a in args:
        if not skip and a and not a.startswith("-"):
            words.append(a)
        skip = not skip and a in VALUES.get(program, ())
    if program in PATTERN and not any(re.match(r"-[A-Za-z]*[ef]$|--(?:regexp|expression|file)\b", a) for a in args):
        words = words[1:]
    out = []
    for word in ([] if program == "tr" else words) + fed:
        name = VAR.search(os.path.expandvars(word))
        if not name:
            out += named(word, cwd)
        elif name[1] in loops:
            out += [p for one in loops[name[1]] for p in named(VAR.sub(lambda m: one if m[1] == name[1] else m[0], word), cwd)]
        else:  # its folder is known, or nothing is
            folder = word[:name.start()].rpartition("/")[0]
            out += (named(folder, cwd) if folder else []) or [None]
    return out


def weight(argv: list, cwd: Path, loops: dict) -> int:
    """How many looks a simple command is; 0 — dispatching itself."""
    name, args = os.path.basename(argv[0]), hooklib.no_redirects(argv)[1:]
    if name == "for" and argv[2:3] == ["in"]:
        loops[argv[1]] = argv[3:]
    if not all(free(cwd / os.path.expanduser(os.path.expandvars(p))) for p in hooklib.writes_to(argv)):
        return 1
    if argv[0].startswith("<"):  # $(<file)
        return sum(p is None or not free(p) for p in read_by(argv, [], cwd, loops))
    if name in SILENT or not name or argv[0].startswith(">"):
        return 0
    if name == "git":
        while args[:1] in (["-C"], ["-c"]):
            args = args[2:]
        code = any(CONTENT.fullmatch(a) for a in args[1:])
        if args[:1] in (["diff"], ["show"]):
            files = [p for a in args[1:] if not a.startswith("-") for p in named(a, cwd)]
            return int(code or not (BRIEF & set(args) or args[0] == "diff" and files and all(map(free, files))))
        if args[:1] == ["branch"]:
            return int(not all(a.startswith("-") for a in args[1:]))
        return 0 if args and args[0] in GIT and not (args[0] == "log" and code) else 1
    if re.fullmatch(r"python[\d.]*", name):
        script = next((a for a in args if not a.startswith("-")), "")
        return 0 if re.search(r"/tools/dispatch/(?:workshop\.py|engine\.py|dispatch)$", str(cwd / script)) else 1
    if name not in READERS:
        return 1
    files = read_by(argv, args, cwd, loops)
    if not files and (name in ("ls", "rg") or name in ("grep", "egrep") and any(re.fullmatch(r"-[A-Za-z]*[rR][A-Za-z]*|--recursive", a) for a in args)):
        files = [cwd]
    return sum(p is None or not free(p) for p in files)


def known(data: dict) -> dict:
    """The same call with what the guard can work out itself put in place: a new temporary file, the state folder, $NAME."""
    cmd = (data.get("tool_input") or {}).get("command")
    if data["tool_name"] != "Bash" or not isinstance(cmd, str):
        return data
    cmd = re.sub(r"\$\(mktemp\b[^()]*\)", lambda _: "/tmp/new", cmd)
    cmd = re.sub(r"\$\(python[\d.]* [^()\s]*/tools/dispatch/workshop\.py state\)|\$\{?UML_STATE\}?(?!\w)", lambda _: str(hooklib.state_dir()), cmd)
    return hooklib.with_values({**data, "tool_input": {**data["tool_input"], "command": cmd}})


def looks(data: dict) -> int:
    """How many looks of the dispatcher's own a call is."""
    tool, inp = data["tool_name"], data.get("tool_input") or {}
    if tool == "Bash":
        loops = {}
        return sum(weight(argv, cwd, loops) for argv, cwd in hooklib.bash_commands(known(data)))
    if tool in ("Read", *EDITS):
        path = hooklib.edit_path(data)
        return int(path is not None and not free(path))
    if tool in ("Grep", "Glob"):
        return int(not free(Path(data.get("cwd") or os.getcwd()) / os.path.expanduser(str(inp.get("path") or ""))))
    if tool.startswith("mcp__") and tool.endswith("__publish_files") and isinstance(files := inp.get("files"), list) and files \
            and all(isinstance(f, dict) and under(Path(os.path.realpath(str(f.get("path") or "/"))), hooklib.state_dir()) == BOARD for f in files):
        return 0
    return int(tool in ("WebSearch", "WebFetch") or tool.startswith("mcp__") and not tool.startswith(APP))


def by_hand(data: dict) -> str | None:
    """What only `dispatch` does, whatever the count."""
    if data["tool_name"] in EDITS:
        path = hooklib.edit_path(data)
        return NOT_BY_HAND.format(part) if path and (part := hooklib.protected(path, data)) else None
    copies = {Path(os.path.realpath(p)) for p in hooklib.workshop.copies_dirs()}
    codex = (hooklib.read_json(hooklib.state_dir() / "dispatcher.json") or {}).get("program") == "codex"  # there it may have to wait itself
    for argv, cwd in hooklib.bash_commands(known(data)):
        name = os.path.basename(argv[0])
        if name == "dispatch" and argv[1:2] == ["watch"] and not codex:
            return NO_WATCH
        for word in hooklib.writes_to(argv):
            path = Path(os.path.realpath(cwd / os.path.expanduser(os.path.expandvars(word))))
            if part := hooklib.protected(path, data):
                return NOT_BY_HAND.format(part)
            if name in ("rm", "mv") and copies & {path, *path.parents}:
                return NO_DELETING
    return None


def message(data: dict) -> str | None:
    """Which message of the person, or which wake, this call belongs to."""
    if data.get("prompt_id") or data.get("turn_id"):
        return str(data.get("prompt_id") or data["turn_id"])
    try:
        with open(data.get("transcript_path") or "", "rb") as f:
            size = f.seek(0, os.SEEK_END)
            for back in (TAIL, size):
                f.seek(max(0, size - back))
                if found := MESSAGE.findall(f.read()):
                    return found[-1].decode()
    except OSError:
        pass
    return None


def take(key: str, more: int) -> int | None:
    """Adds the looks of this call; the number used before it — they do not fit any more. Calls of one answer come side by side, so under a lock."""
    path = hooklib.state_dir() / COUNT
    with open(path, "a+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        used = f.read().split().count(key)
        if used + more > LIMIT:
            return used
        if not used:
            f.truncate(0)
        f.write((key + "\n") * more)
    return None


def decide(data: dict) -> str | None:
    if data.get("agent_id") or not data.get("tool_name") or hooklib.role(data) != "dispatcher":
        return None
    if data["tool_name"] in ("Agent", "Task"):
        return NO_SUBAGENT
    if why := by_hand(data):
        return why
    if not (more := looks(data)) or not (key := message(data)):
        return None
    used = take(key, more)
    return None if used is None else HAND_OVER.format(used, more, LIMIT)


if __name__ == "__main__":
    sys.exit(hooklib.run_hook("own-work-guard", decide))
