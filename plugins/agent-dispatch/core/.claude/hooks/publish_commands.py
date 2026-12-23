"""Where a shell command leads: a publishing place, a closed tool or nowhere. The places come from the projects (tools/dispatch/places.py);
who may run the command is decided by publish-guard.py."""
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402

SAFE_FLAGS = {"--version", "-v", "--help", "-h", "--dry-run"}
DEPLOYERS = ("wrangler", "vercel", "netlify", "firebase")  # closed even when no project describes them
ALIASES = {"firebase-tools": "firebase", "netlify-cli": "netlify"}  # npm package → its command
DEPLOYS = {"deploy", "publish", "rollback", "versions", "--prod"}
VERCEL_VALUE = {"--cwd", "--token", "-t", "--scope", "-S", "--team", "-T", "--local-config", "-A", "--global-config", "-Q"}
VERCEL_WORK = {"dev", "build", "env", "login", "logout", "whoami", "ls", "list", "inspect", "logs", "link", "pull", "init", "help", "domains",
               "dns", "certs", "teams", "switch", "project", "projects", "git", "open", "bisect", "telemetry"}  # any other word deploys
FIREBASE_LOOK = (":list", ":open", ":get")
READERS = {"cat", "head", "tail", "less", "bat", "grep", "egrep", "rg", "sed", "awk", "wc", "nl", "ls", "diff", "git", "stat", "file", "chmod"}
WRAPPERS = {"arch", "setsid", "xargs", "script", "find", "parallel"}
RUNNERS = ("npx", "bunx", "pnpx")
MANAGERS = ("npm", "pnpm", "yarn", "bun")
NOT_RUN = {"install", "i", "add", "ci", "ls", "list", "view", "info", "show", "outdated", "update", "up", "why", "explain",
           "remove", "uninstall", "rm", "audit"}  # npm install wrangler — a package name, not a run


# A way past the project's own command. Reading and searching the code never matches: the command must be able to send.
SENDERS = {"curl", "wget", "http", "https", "xh", "curlie"}
INTERPRETER = re.compile(r"(python|node|deno|bun|ruby|perl|php|osascript)[\d.]*$")
INLINE = re.compile(r"-[A-Za-z]*[ceEr]|--eval|--print|-p|eval")
NET = re.compile(r"urllib|requests|httpx|aiohttp|http\.client|api\.http|urlopen|fetch\s*\(|axios|https?\.request|Net::|LWP|socket"
                 r"|subprocess|os\.(?:system|popen)|child_process|curl")
CHANGES = r"\b(?:delete\s+from|update|drop\s+table(?:\s+if\s+exists)?|insert\s+(?:or\s+\w+\s+)?into|replace\s+into|alter\s+table)\s+[\"'`\[]?%s\b"


def goes_past(rule: dict, argv: list[str], cmd: str) -> bool:
    """curl, inline code or sqlite3 that does what ``never`` forbids; cmd is the whole line (pipe, heredoc)."""
    name, rest = os.path.basename(argv[0]), argv[1:]
    own = " ".join(rest)

    def asks(text):
        return "request" in rule and re.search(rule["request"], text)

    def changes(text):
        return "table" in rule and re.search(CHANGES % re.escape(rule["table"]), text, re.I)

    if name in SENDERS:
        return bool(asks(own if rule.get("host", "://") in own or "://" in own else cmd))
    if name == "sqlite3":
        return bool(changes(own if len([a for a in rest if not a.startswith(("-", "<"))]) > 1 else cmd))
    if not INTERPRETER.match(name):
        return False
    inline = next((i for i, a in enumerate(rest) if INLINE.fullmatch(a)), None)
    script = next((a for a in rest if not a.startswith(("-", "<"))), None)
    if inline is None and script:
        return False  # a script file: its text is not read here
    code = cmd if inline is None else " ".join(rest[inline + 1:])
    return bool((asks(code) and NET.search(code)) or ("code" in rule and re.search(rule["code"], code)) or changes(code))


def option_of(argv: list[str], option: str, default: str) -> str:
    """The last value wins, as in argparse; it also takes a short spelling: --tr for --track."""
    value = default
    for i, a in enumerate(argv):
        flag, eq, given = a.partition("=")
        if len(flag) > 3 and option.startswith(flag):
            value = given if eq else (argv[i + 1] if i + 1 < len(argv) else "")
    return value


def tool_name(word: str) -> str:
    name = os.path.basename(word).split("@")[0]
    return ALIASES.get(name, name)


def after_values(argv: list[str], valued) -> list[str]:
    """Words of the line without flags and the values of these flags."""
    return [a for i, a in enumerate(argv) if not a.startswith("-") and not (i and argv[i - 1] in valued)]


def is_script_word(argv: list[str], tool: str) -> bool:
    """npm test -- vercel, npm run lint vercel: a word given to the project's own script."""
    if os.path.basename(argv[0]) not in MANAGERS:
        return False
    words = after_values(argv[1:], ("--prefix", "-C", "--cwd", "--dir", "-w", "--workspace", "--filter", "-F"))
    if words[:1] in (["run"], ["run-script"]):
        return tool_name("".join(words[1:2])) != tool
    short = os.path.basename(argv[0]) != "npm" and not DEPLOYS & set(argv) and words[:1] and words[0] in ("lint", "build", "check", "format", "typecheck")
    return words[:1] in (["test"], ["t"], ["start"]) or bool(short)  # yarn lint vercel


def deploys(tool: str, rest: list[str]) -> bool:
    """Does a tool that no project described send something out."""
    if tool == "vercel":  # without a command, with a folder or a flag it deploys too
        return not VERCEL_WORK & set(after_values(rest, VERCEL_VALUE)[:1])
    if tool == "firebase" and any(a.startswith("hosting:") and not a.endswith(FIREBASE_LOOK) for a in rest):
        return True
    return bool(DEPLOYS & set(rest))


def tool_call(argv: list[str], tool: str) -> list[str] | None:
    """Words after the tool, however it is started: npx with any flags, npm exec, node …/tool.js; None — not this tool."""
    name = os.path.basename(argv[0])
    if tool_name(name) == tool:
        return argv[1:]
    if name == "node":
        at = next((i for i, a in enumerate(argv) if a.endswith((f"{tool}.js", f"/{tool}"))), None)
    elif name in RUNNERS or name in MANAGERS:
        at = next((i for i, a in enumerate(argv) if i and tool_name(a) == tool), None)
        if at and name in MANAGERS and NOT_RUN & set(argv[1:at]):
            return None
        while at and argv[at + 1:at + 2] == [tool]:  # npx -p tool tool deploy
            at += 1
    else:
        return None
    return None if at is None else [a for a in argv[at + 1:] if a != "--"]


def closed_tool(argv: list[str], book) -> str | None:
    """A tool nobody calls by hand (``never`` of a description, DEPLOYERS); reading with it passes."""
    reads: dict[str, list[str]] = {}
    for rule in book.never:
        if "tool" in rule:
            reads.setdefault(rule["tool"], []).extend(rule.get("reads", []))
    for tool in (*reads, *(t for t in DEPLOYERS if t not in reads)):
        rest = tool_call(argv, tool)
        if rest is None:
            continue
        safe = bool(rest) and (rest[0] in SAFE_FLAGS or bool({"--help", "--dry-run"} & set(rest)))
        if tool not in reads:
            if deploys(tool, rest) and not safe and not is_script_word(argv, tool):
                return tool
            continue
        said = " ".join(rest) + " "
        if rest and not safe and not any(said.startswith(r + " ") for r in reads[tool]):
            return tool
    return None


# what npm, pnpm, yarn and bun themselves put out, and scripts of a project that by their name do
OUT = {"publish", "unpublish", "deprecate"}
NPM_VALUE = {"--prefix", "-C", "--cwd", "--dir", "-w", "--workspace", "--filter", "-F", "--registry", "--tag", "--otp", "--access", "--scope", "--userconfig", "--cache", "--loglevel"}


def by_name(script: str) -> bool:
    """deploy, deploy:prod, site-deploy, publish, release:beta; deploy:check and build:release only prepare."""
    words = [w for w in re.split(r"[^a-z0-9]+", re.sub(r"(?<=[a-z])(?=[A-Z])", "-", script).lower()) if w]
    ready = words[-1:] in (["check"], ["test"], ["dry"]) or words[-2:] == ["dry", "run"]
    return not ready and (bool({"deploy", "publish"} & set(words)) or words[:1] == ["release"])


def npm_out(argv: list[str], described=()) -> str | None:
    """`npm publish`, `npm run deploy` and the like: the words of the refusal, or None. described — scripts a place of the workshop speaks for."""
    name, own = tool_name(argv[0]), argv[1:]
    if name == "node":
        script = "".join(own[own.index("--run") + 1:][:1]) if "--run" in own else ""
        return f"node --run {script}" if by_name(script) and script not in described else None
    words = after_values(own, NPM_VALUE)
    if name in RUNNERS or words[:1] in (["exec"], ["x"], ["dlx"]):  # npx npm publish
        inner = words if name in RUNNERS else words[1:]
        return npm_out([inner[0], *own[own.index(inner[0]) + 1:]], described) if inner and tool_name(inner[0]) in MANAGERS else None
    if name not in MANAGERS:
        return None
    if words[:1] == ["workspace"]:  # yarn workspace lib publish
        words = words[2:]
    elif words[:2] == ["workspaces", "foreach"]:
        words = words[2:]
    if name == "yarn" and words[:1] == ["npm"]:
        words = words[1:]
    first, second = (*words, "", "")[:2]
    if {"--help", "-h"} & set(own):
        return None
    if first in OUT or (first == "dist-tag" and second in ("add", "rm", "remove")):
        return None if "--dry-run" in own else f"{name} {first}"
    runs = first in ("run", "run-script", "rum", "urn")
    if name == "npm" and not runs or first == "deploy" and name == "pnpm" and second:  # pnpm deploy <folder> only copies files there
        return None
    script = second if runs else first
    return f"{name} run {script}" if script not in described and script not in NOT_RUN and by_name(script) else None


def script_place(rules, argv: list[str], words: list[str], cwd: Path) -> str | None:
    """The place whose script this is. The first script of the line counts: python3 a.py b.py runs a.py."""
    name = os.path.basename(argv[0])
    if "-m" in argv[:4] and argv.index("-m") + 1 < len(argv):
        i = argv.index("-m") + 1  # python3 -m play_upload
        argv = [argv[0], argv[i].rsplit(".", 1)[-1] + ".py", *argv[i + 1:]]
        if argv[1] == "py_compile.py":
            return None
    head = argv if name.startswith(("python", "node")) else argv[:4]
    path = next((a for a in head if a.endswith((".py", ".mjs"))), "")
    for place, rule in rules:
        if (rule.get("script") != os.path.basename(path) or set(rule.get("unless", [])) & set(argv)
                or ("needs" in rule and rule["needs"] not in argv) or ("word" in rule and rule["word"] not in words)
                or ("folder" in rule and rule["folder"] not in str(cwd / path))):
            continue
        return f"{place}-{option_of(argv, rule['option'], rule['default'])}" if "option" in rule else place
    return None


def closed_npm(argv: list[str], rules) -> str | None:
    said = npm_out(argv, {rule["npm"] for _, rule in rules})
    return said and "!" + said


def channel(argv: list[str], cwd: Path, book) -> str | None:
    """Which way out this command is: a place, "!tool" or None."""
    name = os.path.basename(argv[0])
    if name in READERS:
        return None
    words = [a for a in argv[1:] if not a.startswith("-")]
    if tool := closed_tool(argv, book):
        return "!" + tool
    rules = [(place, rule) for part in (book.places, book.families) for place, item in part.items() for rule in item.get("commands", [])]
    npm = [(place, rule) for place, rule in rules if "npm" in rule]
    if name in MANAGERS:
        runs = bool({"run", "run-script", "rum", "urn"} & set(words)) or (name != "npm" and words[:1] not in (["add"], ["install"]))
        own = argv[:argv.index("--")] if "--" in argv else argv  # after -- are the script's own words
        passed = argv[argv.index("--") + 1:] if "--" in argv else ([] if name == "npm" else argv)  # npm keeps its own flags
        found = next((p for p, r in npm if runs and r["npm"] in own and not set(r.get("unless", [])) & set(passed)), None)
        return found or closed_npm(argv, npm)
    if name in RUNNERS:
        return closed_npm(argv, npm)
    if name == "node" and "--run" in argv[:-1]:
        run = argv[argv.index("--run") + 1]
        if found := next((p for p, r in npm if r["npm"] == run), None) or closed_npm(argv, npm):
            return found
    return script_place(rules, argv, words, cwd)


def shell_lines(argv: list[str], cwd: Path) -> list[tuple[list[str], Path]]:
    """The command itself and the line inside npx -c '…', npm exec --call '…'."""
    out = [(argv, cwd)]
    if os.path.basename(argv[0]) in (*RUNNERS, *MANAGERS):
        for i, a in enumerate(argv[:-1]):
            if a in ("-c", "--call") and " " in argv[i + 1]:
                out += hooklib.commands(argv[i + 1], cwd)
        out += [c for a in argv if a.startswith("--call=") for c in hooklib.commands(a[7:], cwd)]
    return out


def way_of(argv: list[str], cwd: Path, book) -> str | None:
    """channel(), also behind script, xargs, find -exec…"""
    name = os.path.basename(argv[0])
    if name == "find":
        runs = [argv[i + 1:] for i, a in enumerate(argv) if a in ("-exec", "-execdir", "-ok", "-okdir")]
        runs = [r[:next((i for i, a in enumerate(r) if a in (";", "+")), len(r))] for r in runs]
        argv = ["find", *(a for r in runs if r and os.path.basename(r[0]) not in READERS for a in r)]
    wrapped = name in WRAPPERS
    starts = range(len(argv)) if wrapped else (0,)
    return next((w for i in starts if not argv[i].startswith("-") and (w := channel(argv[i:], cwd, book))), None)
