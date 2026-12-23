"""What a command of npm, pnpm, yarn, bun or npx runs and whether it may send something out. Not a hook itself: publish_commands.py asks."""
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shell_lines import commands, no_redirects  # noqa: E402

ALIASES = {"firebase-tools": "firebase", "netlify-cli": "netlify"}  # npm package → its command
RUNNERS = ("npx", "bunx", "pnpx")
MANAGERS = ("npm", "pnpm", "yarn", "bun")


def tool_name(word: str) -> str:
    name = os.path.basename(word).split("@")[0]
    return ALIASES.get(name, name)


# A package manager's command. The rule is turned over: a word of sending stops it unless the command is on the short list of safe ones, because
# all the ways to write a sending cannot be listed. A false stop is cheaper than a miss. What does not have such a word is not looked at.
SENDS = re.compile(r"publish|deploy|release", re.I)
SENDS_TOO = ("deprecate", "undeprecate", "dist-tag", "dist-tags")
NPM_WHOLE = ("publish", "unpublish", *SENDS_TOO)  # npm takes a shortened command: npm publ
TAG_READS = ("ls", "list")
# commands after which such a word is only a name: reading, installing, the package's own files
SAFE = {"install", "i", "add", "ci", "remove", "uninstall", "rm", "ls", "list", "ll", "view", "info", "show", "outdated", "update", "up", "upgrade", "why",
        "explain", "audit", "search", "help", "docs", "pack", "version", "pkg"}
# scripts and tools of ordinary work: such a word among their arguments is a file, a filter or a mode
CHECKS = {"test", "t", "tst", "lint", "format", "typecheck", "check"}
CHECKERS = {"eslint", "prettier", "stylelint", "biome", "tsc", "vitest", "jest", "mocha", "playwright"}
RUN = {"run", "run-script", "rum", "urn"}
EXEC = {"exec", "x", "dlx"}
# Options before the command: with a value, without one. Any other `--option` may take the next word or not, then the command is not known;
# `--option=value` is always one word. The same letter means different things in different programs.
OPTIONS = {"npm": ({"--prefix", "-C", "-w", "--workspace", "--registry"}, {"-s", "--silent", "--if-present", "-ws", "--workspaces", "-y", "--yes", "--dry-run", "--help", "-h"}),
           "pnpm": ({"-C", "--dir", "--filter", "-F"}, {"-r", "--recursive", "-w", "--workspace-root", "-s", "--silent", "--if-present", "--help", "-h"}),
           "yarn": ({"--cwd"}, {"-s", "--silent", "--help", "-h"}),
           "bun": ({"--cwd", "--filter", "-F"}, {"--silent", "--bun", "--if-present", "--help", "-h"}),
           "npx": ({"-p", "--package", "--prefix", "-w", "--workspace"}, {"-y", "--yes", "--no", "--no-install", "-q", "--quiet", "--bun"})}
NOT_KNOWN = "?"
READERS = {"cat", "head", "tail", "less", "bat", "grep", "egrep", "rg", "sed", "awk", "wc", "nl", "ls", "diff", "git", "stat", "file", "chmod"}
# Programs of the system in the line of npx -c '…': npx adds nothing to them, so they are judged as outside of it
OF_THE_SYSTEM = READERS | {"cd", "pushd", "echo", "printf", "true", "false", "pwd", "test", "[", "[[", "for", "do", "done", "fi", "exit", "export", "sleep", "date", "sort",
                           "uniq", "cut", "tr", "jq", "cp", "mv", "rm", "mkdir", "rmdir", "touch", "ln", "tar", "zip", "corepack"}
INTERPRETER = re.compile(r"(python|node|deno|bun|ruby|perl|php|osascript)[\d.]*$")


def manager_of(word: str) -> str:
    """npm, pnpm, yarn, bun, npx… by the name of the program: npm@10, yarnpkg, NPM on a disk without case."""
    name = tool_name(word).lower()
    return {"yarnpkg": "yarn", "pn": "pnpm"}.get(name, name)


def unwrapped(argv: list[str]) -> list[str]:
    """corepack pnpm@9 publish, node …/npm-cli.js publish → the manager's own command."""
    name = os.path.basename(argv[0])
    if name == "corepack":
        at = next((i for i, a in enumerate(argv) if i and manager_of(a) in (*MANAGERS, *RUNNERS)), None)
        return argv[at:] if at else argv
    if name == "node":
        for i, a in enumerate(argv[1:], 1):
            if found := re.fullmatch(r"(npm|npx)-cli\.js|(pnpm|pnpx|yarn)(?:-[\d.]+)?\.[cm]?js", os.path.basename(a)):
                return [found[1] or found[2], *argv[i + 1:]]
            if not a.startswith("-"):
                break
    return argv


def next_word(words: list[str], name: str) -> tuple[str, list[str], bool]:
    """(the first word that is not an option or its value, what follows it, is it certain)."""
    valued, plain = OPTIONS["npx" if name in RUNNERS else name]
    sure, i = True, 0
    while i < len(words):
        a = words[i]
        if a == "--":
            i += 1
            return "".join(words[i:i + 1]), words[i + 1:], sure
        if not a.startswith("-"):
            return a, words[i + 1:], sure
        if a in valued:
            sure = sure and i + 1 < len(words) and not words[i + 1].startswith("-")
            i += 1
        elif not (a in plain or a.startswith("--") and "=" in a):
            sure = False
        i += 1
        sure = sure and words[i:i + 1] not in (["true"], ["false"], ["null"])  # npm --silent false publish
    return "", [], sure


def without_places(words: list[str], name: str) -> list[str]:
    """Without the values of known options: a folder called release sends nothing."""
    valued = OPTIONS["npx" if name in RUNNERS else name][0]
    own = words[:words.index("--")] if "--" in words else words
    kept = [a for i, a in enumerate(own) if not (i and own[i - 1] in valued) and a.partition("=")[0] not in valued]
    return kept + words[len(own):]


def switched_on(words: list[str], flag: str, name: str) -> bool:
    """Is it really the manager's own option: once, before `--`, not a value of the word before it, not turned off by the word after it."""
    own = words[:words.index("--")] if "--" in words else words
    said = [i for i, a in enumerate(own) if a == flag or len(flag) > 2 and a.startswith("-") and flag[2:] in a]
    if len(said) != 1 or own[said[0]] != flag:
        return False
    before, after = own[:said[0]][-1:], own[said[0] + 1:][:1]
    return (not before or not before[0].startswith("-") or "=" in before[0] or before[0] in OPTIONS[name][1]) \
        and (not after or not re.search(r"^(false|null|no|0|off)$|[$`]", after[0], re.I))


def head(script: str) -> str:
    return re.split(r"[:._-]", script)[0].lower()


def script_of(argv: list[str]) -> str:
    """The package.json script this command surely runs, or ''. pnpm, yarn and bun run it by its bare name too."""
    name = manager_of(argv[0])
    if name == "node":
        return next((a[6:] if "=" in a else "".join(argv[i + 1:i + 2]) for i, a in enumerate(argv) if a == "--run" or a.startswith("--run=")), "")
    if name not in MANAGERS:
        return ""
    first, rest, sure = next_word(argv[1:], name)
    if first in RUN:
        first, rest, still = next_word(rest, name)
        return first if sure and still else ""
    return first if sure and name != "npm" and first not in SAFE | EXEC | {"publish", "unpublish"} else ""


def call_lines(words: list[str], name: str) -> tuple[list[str], list[str]]:
    """(the shell lines given to exec itself: -c '…', --call='…'; the other words). After the tool the same letter is the tool's own option; npm takes its options anywhere."""
    lines, others, i = [], [], 0
    while i < len(words):
        flag, eq, value = words[i].partition("=")
        if words[i] == "--" or name != "npm" and not words[i].startswith("-") and not (i and words[i - 1] in OPTIONS["npx" if name in RUNNERS else name][0]):
            break
        if flag == "-c" or len(flag) > 4 and "--call".startswith(flag):  # npm takes a shortened option: --cal
            lines.append(value if eq else "".join(words[i + 1:i + 2]))
            i += 1 if eq else 2
        else:
            others.append(words[i])
            i += 1
    return lines, others + words[i:]


def line_out(line: str, judged) -> bool:
    """Does the line of npx -c '…' run a tool of a package that may send something out: `lerna publish` there is `npx lerna publish`. Commands of
    package managers, interpreters and closed tools in it are judged apart: publish_commands.shell_lines()."""
    for argv, _ in commands(line):
        argv = no_redirects(argv)
        runs = [argv]
        if argv and os.path.basename(argv[0]) == "find":
            runs = [argv[i + 1:] for i, a in enumerate(argv) if a in ("-exec", "-execdir", "-ok", "-okdir")]
        for run in filter(None, runs):
            name = os.path.basename(run[0])
            if not (name in OF_THE_SYSTEM or INTERPRETER.match(name) or manager_of(name) in (*MANAGERS, *RUNNERS)) and npm_out(["npx", "--", *run], judged):
                return True
    return False


def npm_out(argv: list[str], judged=()) -> str | None:
    """The words of the refusal, "?…" when it is not clear what runs, or None. judged — tools closed_tool() has already looked at."""
    name, own = manager_of(argv[0]), argv[1:]
    if name == "node":
        script = script_of(argv)
        return f"node --run {script}" if SENDS.search(script) else None
    if name not in MANAGERS and name not in RUNNERS:
        return None
    first, rest, sure = ("exec", own, True) if name in RUNNERS else next_word(own, name)
    short = [c for c in NPM_WHOLE if name == "npm" and len(first) > 2 and c.replace("-", "").startswith(first.replace("-", "").lower())]
    said = f"{name} {' '.join(own)}"[:80]
    if not sure:
        loose = any(len(a) > 3 and c.startswith(a) for a in own for c in NPM_WHOLE) if name == "npm" else False
        return NOT_KNOWN + said if loose or any(SENDS.search(a) or a in SENDS_TOO for a in own) else None
    if first in SAFE:
        return None
    if name == "yarn" and first in ("workspace", "workspaces", "npm"):  # yarn workspace lib …, yarn workspaces foreach …, yarn npm publish
        rest = rest if first == "npm" else next_word(rest, name)[1]
        return npm_out(["yarn", *rest], judged) if rest else None
    if first in EXEC:
        lines, rest = call_lines(rest, name)
        if any(line_out(line, judged) for line in (*lines, *(call_lines(own, name)[0] if name == "npm" else ()))):  # npm --call='…' exec
            return said
        tool, after, sure = next_word(rest, name)
        if manager_of(tool) in (*MANAGERS, *RUNNERS) and sure:
            return npm_out([tool, *after], judged) if name in RUNNERS or "--" in rest or "--dry-run" not in after else said
        if sure and (tool_name(tool) in judged or tool_name(tool) in CHECKERS):
            return None
        return (said if sure else NOT_KNOWN + said) if any(SENDS.search(a) for a in ([tool, *after] if sure else rest)) else None
    if first in SENDS_TOO or short or (name == "yarn" and first == "tag"):
        if first in ("dist-tag", "dist-tags", "tag") and (read := next_word(rest, name)) and read[2] and read[0] in TAG_READS:
            return None
        if any(switched_on(own, flag, name) for flag in ("--help", "-h")):
            return None
        return None if name == "npm" and short in (["publish"], ["unpublish"]) and switched_on(own, "--dry-run", name) else said
    if first in ("publish", "unpublish"):
        real = ("--help", "-h", *(("--dry-run",) if name in ("pnpm", "bun") else ()))  # yarn 1 does not know --dry-run and publishes
        return None if any(switched_on(own, flag, name) for flag in real) else said
    script, args = first, rest
    if first in RUN:
        script, args, sure = next_word(rest, name)
        if not sure:
            return NOT_KNOWN + said if any(SENDS.search(a) for a in own) else None
    if SENDS.search(script):
        return f"{name} run {script}" if first in RUN else f"{name} {script}"
    if head(script) in CHECKS:
        return None
    args = [a for a in (without_places(args, name) if name == "npm" else args) if SENDS.search(a)]  # the others give the script all that follows
    if head(script) == "build":  # a release build is a build; a build told to deploy is not
        args = [a for a in args if re.search("publish|deploy", a, re.I)]
    return said if args else None
