"""Programs that start another command: npx, npm exec, find -exec, xargs, git rebase -x… The one place that opens them: shell_lines.linked()
asks it for every command, so each guard judges what is inside as if it were written directly. Not a hook itself.

Only what is named here is opened. An option that is not known may take the next word or not: then both readings are judged."""
from __future__ import annotations  # an old Python must load the file: hooklib then says that it is old

import os
from pathlib import Path
import re

# npm package → its command
ALIASES = {"firebase-tools": "firebase", "netlify-cli": "netlify", "claude-code": "claude"}
RUNNERS = ("npx", "bunx", "pnpx")
MANAGERS = ("npm", "pnpm", "yarn", "bun")
RUN = {"run", "run-script", "rum", "urn"}
EXEC = {"exec", "x", "dlx"}
# commands of a manager after which a word is only a name: reading, installing, the package's own files
SAFE = {"install", "i", "add", "ci", "remove", "uninstall", "rm", "ls", "list", "ll", "view", "info", "show", "outdated", "update", "up", "upgrade", "why",
        "explain", "audit", "search", "help", "docs", "pack", "version", "pkg"}
# scripts and tools of ordinary work: a word among their arguments is a file, a filter or a mode
CHECKS = {"test", "t", "tst", "lint", "format", "typecheck", "check"}
CHECKERS = {"eslint", "prettier", "stylelint", "biome", "tsc", "vitest", "jest", "mocha", "playwright"}
WORK = CHECKS | {"build", "start", "dev", "publish", "unpublish"}  # their name is a script or a command of the manager, not a program
# Options before the command: with a value, without one. Any other `--option` may take the next word or not, then the command is not known;
# `--option=value` is always one word. The same letter means different things in different programs.
OPTIONS = {"npm": ({"--prefix", "-C", "-w", "--workspace", "--registry"}, {"-s", "--silent", "--if-present", "-ws", "--workspaces", "-y", "--yes", "--dry-run", "--help", "-h"}),
           "pnpm": ({"-C", "--dir", "--filter", "-F"}, {"-r", "--recursive", "-w", "--workspace-root", "-s", "--silent", "--if-present", "--help", "-h"}),
           "yarn": ({"--cwd"}, {"-s", "--silent", "--help", "-h"}),
           "bun": ({"--cwd", "--filter", "-F"}, {"--silent", "--bun", "--if-present", "--help", "-h"}),
           "npx": ({"-p", "--package", "--prefix", "-w", "--workspace"}, {"-y", "--yes", "--no", "--no-install", "-q", "--quiet", "--bun"})}
FOLDER = {"pnpm": ("-C", "--dir"), "yarn": ("--cwd",), "bun": ("--cwd",)}  # the command runs there; npm runs it where it stands
# the same for programs of the system
SYSTEM = {"xargs": ({"-I", "-n", "-P", "-L", "-s", "-E", "-R", "-J", "-S", "-a", "-d", "--max-args", "--max-procs", "--arg-file", "--delimiter"},
                    {"-0", "-r", "-t", "-p", "-o", "-x", "-i", "--null", "--no-run-if-empty", "--verbose"}),
          "arch": ({"-arch", "-d", "-e"}, {"-x86_64", "-arm64", "-arm64e", "-i386", "-c"}),
          "setsid": (set(), {"-c", "-f", "-w", "--ctty", "--fork", "--wait"}),
          "script": ({"-t", "-T", "-O", "-I", "-B"}, {"-a", "-e", "-f", "-F", "-k", "-p", "-q", "-r", "-d"}),
          "parallel": ({"-j", "--jobs", "-a", "--colsep", "--delay", "-n", "-N", "-I", "-S", "--joblog", "--results", "--timeout", "--retries", "-L", "--halt"},
                       {"-k", "--keep-order", "-q", "-v", "-u", "-X", "-m", "-t", "-0", "--bar", "--eta", "--ungroup", "--will-cite", "--dry-run"})}
# packages whose words are a command
LAUNCHERS = {"cross-env": (set(), set()), "dotenv": ({"-e", "-p"}, {"-o", "--override"}), "env-cmd": ({"-f", "--file", "-e", "--environments", "-r", "--rc-file"}, {"--no-override", "--silent"}),
             "tsx": (set(), set()), "ts-node": (set(), set())}
GIT = ({"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env", "--super-prefix"}, {"-p", "-P", "--no-pager", "--bare", "--paginate"})
OPENED = (*SYSTEM, *LAUNCHERS, "find", "concurrently", "nodemon", "cross-env-shell")
ASSIGN = re.compile(r"[A-Za-z_]\w*=")


def tool_name(word: str) -> str:
    name = os.path.basename(word).split("@")[0]
    return ALIASES.get(name, name)


def manager_of(word: str) -> str:
    """npm, pnpm, yarn, bun, npx… by the name of the program: npm@10, yarnpkg, NPM on a disk without case."""
    name = tool_name(word).lower()
    return {"yarnpkg": "yarn", "pn": "pnpm"}.get(name, name)


def options_of(name: str):
    return OPTIONS["npx" if name in RUNNERS else name]


def head(script: str) -> str:
    return re.split(r"[:._-]", script)[0].lower()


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


def steps(word: str, valued, plain) -> tuple[int, ...]:
    """How many words this option takes, itself included; both answers when it is not known."""
    if word in valued:
        return (2,)
    if word in plain or word.startswith("--") and "=" in word:
        return (1,)
    if not word.startswith("--"):  # -0n1, -I{}
        for i, ch in enumerate(word[1:], 2):
            if "-" + ch in valued:
                return (1,) if word[i:] else (2,)
            if "-" + ch not in plain:
                return (1, 2)
        return (1,)
    return (1, 2)


def reached(words: list[str], valued=(), plain=()) -> tuple[set[int], list[int]]:
    """(where an option may stand, where the first word that is neither an option nor its value may stand)."""
    found, seen, todo = set(), set(), [0]
    while todo:
        i = todo.pop()
        if i in seen or i >= len(words):
            continue
        if words[i] == "--":
            found |= {i + 1} if i + 1 < len(words) else set()
        elif words[i].startswith("-"):
            seen.add(i)
            todo += [i + n for n in steps(words[i], valued, plain)]
        else:
            found.add(i)
    return seen, sorted(found)


def starts(words: list[str], valued=(), plain=()) -> list[int]:
    return reached(words, valued, plain)[1]


def call_lines(words: list[str], name: str) -> tuple[list[str], list[str]]:
    """(the shell lines given to exec itself: -c '…', -yc '…', --call='…'; the other words). After the tool the same letter is the tool's own option;
    npm takes its options anywhere before `--`."""
    lines, others, i = [], [], 0
    own = range(len(words)) if name == "npm" else reached(words, *options_of(name))[0]
    while i < len(words) and words[i] != "--":
        flag, eq, value = words[i].partition("=")
        if i in own and (re.fullmatch(r"-[a-zA-Z]*c", flag) or len(flag) > 4 and "--call".startswith(flag)):  # npm takes a shortened option: --cal
            lines.append(value if eq else "".join(words[i + 1:i + 2]))
            i += 1 if eq else 2
        else:
            others.append(words[i])
            i += 1
    return lines, others + words[i:]


def of_manager(argv: list[str]) -> tuple[list[list[str]], list[str]]:
    """(commands, shell lines) that npx, npm exec, yarn <tool>… start. A script of npm is not a command: only package.json knows what it is."""
    name, own = manager_of(argv[0]), argv[1:]
    options, out, lines = options_of(name), [], []

    def start(tool: str, rest: list[str]) -> None:
        out.append([tool, *rest])
        if tool not in (*CHECKERS, *OPENED) and manager_of(tool) not in (*MANAGERS, *RUNNERS):  # a tool nobody knows may start its -c '…' too; one word is its mode
            lines.extend(line for line in call_lines([a for a in rest if a != "--"], "npm")[0] if " " in line)

    def tools(words: list[str]) -> None:
        said, words = call_lines(words, name)
        lines.extend(said)
        for i in starts(words, *options):
            tool, rest = tool_name(words[i]), words[i + 1:]
            if "--" in rest and tool not in CHECKERS:  # npx some-launcher -- command
                out.append(rest[rest.index("--") + 1:])
            start(tool, rest[1:] if rest[:1] == ["--"] else rest)  # npm exec tool -- its words

    if name in RUNNERS:
        tools(own)
        return out, lines
    for i in starts(own, *options):
        first, rest = own[i], own[i + 1:]
        if first in EXEC:
            if name == "npm":  # npm --call=vercel exec
                lines.extend(call_lines(own, name)[0])
            tools(rest)
        elif name == "yarn" and first in ("workspace", "workspaces"):  # yarn workspace lib …, yarn workspaces foreach -A …
            for at in starts(rest, *options):
                more, said = of_manager(["yarn", *rest[at + 1:]])
                out.extend(more)
                lines.extend(said)
        elif name != "npm":
            for script in ([rest[at:] for at in starts(rest, *options)] if first in RUN else [own[i:]]):
                if head(script[0]) not in WORK and (first in RUN or script[0] not in SAFE):
                    start(tool_name(script[0]), script[1:])
    return out, list(dict.fromkeys(lines))


def of_git(argv: list[str]) -> tuple[list[list[str]], list[str]]:
    """(commands, shell lines) that git itself would run: every rebase --exec, submodule foreach, bisect run."""
    started, lines = [], []
    for at in starts(argv[1:], *GIT):
        sub, args = argv[at + 1], argv[at + 2:]
        if sub == "rebase":
            found = [(i, m[1] or m[2]) for i, a in enumerate(args) if (m := re.fullmatch(r"--exec(?:=(.*))?|-[a-z]*x(.*)", a, re.S))]
            lines += [own or " ".join(args[i + 1:i + 2]) for i, own in found]
        lead = {"submodule": "foreach", "bisect": "run"}.get(sub)
        if lead in args:
            words = [a for a in args[args.index(lead) + 1:] if a != "--recursive"]
            started.append(words)  # sh -c 'two words': joined, the quotes would be lost
            if sub == "submodule" or len(words) == 1:
                lines.append(" ".join(words))
    return started, lines


def of_script(own: list[str]) -> tuple[list[list[str]], list[str]]:
    """Linux: script -qc 'line' file, script file -c 'line'; macOS: script -q file command, and -c there belongs to the command."""
    valued, plain = SYSTEM["script"]
    begins = starts(own, valued | {"-c", "--command"}, plain)
    started, options = [], [own[:i] for i in begins] or [own]
    for i in begins:
        if own[i + 1:i + 2] and own[i + 1].startswith("-"):
            options.append(own[i + 1:])
        else:
            started.append(own[i + 1:])
    lines = [line for words in options for i, a in enumerate(words)
             for line in ([a.partition("=")[2]] if a.startswith("--command=") else words[i + 1:i + 2] if re.fullmatch(r"-[a-zA-Z]*c|--command", a) else [])]
    return started, list(dict.fromkeys(lines))


def folder_of(argv: list[str], cwd: Path) -> Path:
    """pnpm -C lib exec …, git -C lib rebase -x …: where the command inside runs."""
    argv = unwrapped(argv)
    name = os.path.basename(argv[0])
    flags = ("-C",) if name == "git" else FOLDER.get(manager_of(name), ())
    for i, a in enumerate(argv[1:-1], 1):
        flag, eq, value = a.partition("=")
        if a in flags:
            cwd = cwd / os.path.expanduser(argv[i + 1])
        elif eq and flag in flags and flag.startswith("--"):
            cwd = cwd / os.path.expanduser(value)
        elif a in EXEC | RUN or a == "--":
            break
    return cwd


def inside(argv: list[str]) -> tuple[list[list[str]], list[str]]:
    """(commands as words, shell lines) that this command starts itself. One level: the caller asks again for each of them."""
    argv = unwrapped(argv)
    name, own = tool_name(argv[0]), argv[1:]
    if manager_of(name) in (*RUNNERS, *MANAGERS):
        return of_manager(argv)
    if name == "git":
        return of_git(argv)
    if name == "find":
        runs = [own[i + 1:] for i, a in enumerate(own) if a in ("-exec", "-execdir", "-ok", "-okdir")]
        return [r[:next((i for i, a in enumerate(r) if a in (";", "+")), len(r))] for r in runs], []
    if name == "script":
        return of_script(own)
    if name == "parallel":  # parallel command ::: values; without a command the values are commands
        at = next((i for i, a in enumerate(own) if a.startswith(":::")), len(own))
        begins = starts(own[:at], *SYSTEM[name])
        return [], [" ".join(own[i:at]) for i in begins] or own[at + 1:]
    if name == "concurrently":
        return [], [a for a in own if not a.startswith("-")]
    if name == "nodemon":
        return [], [own[i + 1] for i, a in enumerate(own[:-1]) if a in ("-x", "--exec")]
    if name == "cross-env-shell":
        return [], [" ".join(own)]
    if name in SYSTEM or name in LAUNCHERS:
        if name == "cross-env":
            own = own[next((i for i, a in enumerate(own) if not ASSIGN.match(a)), len(own)):]
        return [own[i:] for i in starts(own, *(SYSTEM.get(name) or LAUNCHERS[name]))], []
    return [], []
