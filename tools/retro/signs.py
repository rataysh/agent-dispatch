"""Signs in a text: whose refusal it is, what error, is the owner displeased, the main program of a command."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dispatch"))
import speech  # noqa: E402  words of the languages this workshop knows

SPEECH = speech.local()

HOOK = re.compile(r"(?:(?:Pre|Post)ToolUse:([\w:\-]+) hook (?:blocking )?error:|Permission denied for (\w+):)\s*(?:\[([\w\-]+)\])?\s*(.*)", re.S)
PERMISSION = (
    ("auto permission check", re.compile(r"denied by the Claude Code auto mode classifier\. Reason: (\[[^\]]+\])")),
    ("auto permission check gave no verdict", re.compile(r"auto mode classifier gave no (verdict)")),
    ("built-in guard against deletion", re.compile(r"denied by a (built-in) Claude Code safety check")),
    ("another working copy", re.compile(r"This agent is (isolated) in the worktree")),
    ("starting a session is not allowed", re.compile(r"^(Not started|Start sessions only)")),
    ("denied by settings", re.compile(r"Permission to use (\w+) with command .* has been denied")),
    ("waiting with sleep is not allowed", re.compile(r"(Blocked: sleep)")),
)
NOISE = re.compile(r"^(?:<tool_use_error>)?(?:Cancelled|This call has not run, because a message|Interrupted$|"
                   r"\[Tool call interrupted|\[Request interrupted)")
ERROR_SURE = re.compile(r"\b\w*(?:Error|Exception)\b\s*(?:\[\w+\])?:|^(?:fatal|error|usage)\b.*:|: (?:No such file|command not found|Permission denied)|"
                        r"^not ok\b", re.I)
CLEAN, ERROR_LINE = SPEECH.no_errors, SPEECH.error
PY_LAST = re.compile(r"^(?:[\w.]+(?:Error|Exception|Exit|Interrupt|Warning)\b.*)$")
SHELL_LIKE = re.compile(r"^(?:cd|export|set|source|\.|sleep|echo|printf|mkdir|rm|cat|ls|true|trap|if|then|do|done|for|"
                        r"while|until|fi|else|wait|read|test|\[+|\{|\}|\(|local|unset|time|timeout|nohup|env)$")
LOCK = re.compile(rf"mkdir\s+[^\n;|&]*(?:lock|\$L\b)|\bflock\b|{SPEECH.any('lock_busy')}", re.I)
LOOP = re.compile(r"\b(?:while|until|for)\b.{0,400}?\bsleep\s+\d|\bsleep\s+\d{2,}", re.S)
LOOP_BODY = re.compile(r"\b(?:while|until|for)\b.*?[;&\n]\s*done\b|\bsleep\s+\d+", re.S)
TIMED_OUT = re.compile(r"(?i)timed out after|moved to the background .{0,40}after running")
READERS = {"sed", "cat", "grep", "rg", "head", "tail", "ls", "wc", "find", "awk", "git show", "git diff", "git log", "git status",
           "python3 (own code)", "cp", "mv", "open"}


def denial(text, tool=""):
    """(kind, name, explanation) of a refusal, or None."""
    m = HOOK.search(text[:600])
    if m:
        on = m.group(1) or m.group(2)
        return "hook", m.group(3) or "hook on " + on, m.group(4)
    for name, rx in PERMISSION:
        m = rx.search(text[:1500])
        if m:
            extra = " " + m.group(1) if m.group(1).startswith("[") else ""
            return "permission", name + extra, text
    return None


def stop_hook(command, text):
    """The Stop hook that did not let the turn end; waking the dispatcher is not a refusal."""
    if "wake.sh" in command:
        return None
    m = re.match(r"\s*\[([\w\-]+)\]", text) or re.search(r"([\w\-]+)\.(?:py|sh)\"?\s*$", command)
    return m.group(1) if m else "Stop hook"


def rejected(text):
    return text.startswith("The user doesn't want to")


def error_line(text):
    """The line that names the error: the last one of a traceback, otherwise the first that looks like an error."""
    text = re.sub(r"</?tool_use_error>", "", text)
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    if lines and re.match(r"^Exit code \d+$", lines[0]):
        lines = lines[1:]
    if not lines:
        return ""
    for i, line in enumerate(lines):
        if line.startswith("Traceback (most recent"):
            return next((x for x in lines[i + 1:] if PY_LAST.match(x)), lines[-1])
    lines = [x for x in lines if not CLEAN.search(x)] or lines[-1:]
    sure = next((x for x in lines if ERROR_SURE.search(x)), None)
    return sure or next((x for x in lines if ERROR_LINE.search(x)), lines[-1])


def normal(line, limit=110):
    """Without numbers, paths and hashes: the same error or command from different chats gives one line."""
    line = re.sub(r"(?:~|\$\w+|\$\{\w+\}|/[\w.\-]+)(?:/[^\s\"':,;)]*)+", lambda m: "…/" + m.group(0).rsplit("/", 1)[-1], line)
    line = re.sub(r"\b(const|let|var) \w+ =", r"\1 X =", line)
    line = re.sub(r"\b[0-9a-f]{7,40}\b", "#", line)
    line = re.sub(r"\d+(?:[.,]\d+)*", "N", line)
    return " ".join(line.replace('"', "'").split())[:limit]


def strip_heredocs(cmd):
    return re.sub(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n.*?\n\s*\2(?=\s|$)", r" <<\2\3\n", cmd, flags=re.S)


def without_sources(cmd):
    """Without files the command writes into the project: that is product or tool code, not manual work."""
    def cut(m):
        target = re.search(r">>?\s*[\"']?([^\s\"'<>|;&]+)", m.group(1))
        keep = not target or re.search(r"scratch|/tmp/|^\$", target.group(1))
        return m.group(0) if keep else m.group(1) + "\n"
    return re.sub(r"([^\n]*<<-?\s*(['\"]?)(\w+)\2[^\n]*)\n.*?\n\s*\3(?=\s|$)", cut, cmd, flags=re.S)


def program(cmd):
    """The main thing in a command: its own script, otherwise the first meaningful program with a subcommand."""
    bare = strip_heredocs(cmd)
    m = re.search(r"(?:^|[\s;&|(/\"'])([\w.\-]+\.(?:py|mjs|js|sh))(?=[\s;&|)\"']|$)", bare)
    if m and not re.search(r"\b(?:sed|cat|grep|head|tail|wc|ls)\b[^\n;&|]*" + re.escape(m.group(1)), bare):
        return m.group(1)
    fallback = ""
    for part in re.split(r"[\n;&|]+", bare):
        words = [w for w in part.split() if not re.match(r"^\w+=", w)]
        if not words or SHELL_LIKE.match(words[0]) or words[0].startswith("#"):
            continue
        name = words[0].rsplit("/", 1)[-1]
        if name in ("git", "npm", "npx", "agent-term", "dispatch", "wrangler", "gh") and len(words) > 1:
            sub = [w for w in words[1:] if re.match(r"^[a-z][\w\-]*$", w)]
            name += " " + sub[0] if sub else ""
        elif name in ("python3", "node") and "<<" in part:
            name += " (own code)"
        if name not in READERS:
            return name
        fallback = fallback or name     # reading and editing are background: the main thing usually comes later
    return fallback or "shell"


def waits(cmd):
    """("waited" | "work under a shared lock", for what), or None: the command just works.

    A sleep loop before its own long program is not waiting: the chat does not show what took how long.
    """
    bare = strip_heredocs(cmd)
    if LOCK.search(bare) and LOOP.search(bare):     # without a loop a busy lock is just skipped
        return "work under a shared lock", "how much of it was waiting is not visible"
    if LOOP.search(bare) and program(LOOP_BODY.sub("\n", bare)) in READERS | {"shell", "ps", "pgrep", "uptime", "date"}:
        return "waited", "a background task, polled in a loop"
    return None


STRONG = SPEECH.lists("displeased")
WEAK = [*SPEECH.lists("maybe_displeased"), re.compile(r"\?\s*\?|!\s*!")]


QUOTED = re.compile(r"\"[^\"\n]{15,}\"|«[^»\n]{15,}»")      # the owner quotes an agent: not their own words


def displeasure(text):
    """0 — calm, 1 — a hint, 2 and more — a correction. Reads the beginning: the end of a long message is already a new task."""
    head = QUOTED.sub(" ", text)[:900]
    return 2 * sum(bool(r.search(head)) for r in STRONG) + sum(bool(r.search(head)) for r in WEAK)


def stems(text):
    return {w[:5] for w in re.findall(r"[^\W\d_]{4,}", text.lower())}


def same_request(a, b):
    """Looks like the same request in other words."""
    x, y = (stems(re.sub(r"\S*/\S*|\[Image[^\]]*\]", " ", t)) for t in (a, b))
    return min(len(x), len(y)) >= 8 and len(x & y) / min(len(x), len(y)) >= 0.6
