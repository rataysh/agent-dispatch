#!/usr/bin/env python3
"""PreToolUse(Bash) hook — launched agents and the dispatcher do not overwrite or dodge git checks.

Why: "no force-push, no foreign changes lost,
no keys and caches in git" was only prose. Denied:
- ``git push`` with --force, -f, --force-with-lease, --mirror, a ``+refspec``, or deleting ``main``;
- ``--no-verify`` (``commit -n``) and ``-c core.hooksPath=…``;
- ``git reset --hard origin/…`` (``@{u}``, ``FETCH_HEAD``);
- moving ``refs/remotes/…`` by hand (update-ref, a fetch or push that gives them another branch, another address of origin): cards and publishing places are read
  from origin/main;
- the same through ``--config-env`` and the variables ``GIT_CONFIG…``, ``GIT_DIR``, ``GIT_WORK_TREE``;
- ``git commit`` of Library/, Temp/, node_modules/, files of keys (tools/dispatch/secret_search.py), or of conflict markers.
A run whose project lives in another repository (UML_REPO) commits only there and pushes only its own ``wt/…`` branch: main there takes
work from ``dispatch merge`` alone; ``gh`` for it does not touch pull requests, releases and settings.
A researcher (UML_ROLE=research) does not commit, merge or push at all. A plain push to main is allowed on purpose.
Roles: UML_ROLE (lead, worker) or the chat of dispatcher.json; an ordinary chat passes. The guard failed — denied.

    printf '{"tool_name":"Bash","tool_input":{"command":"git push -f"}}' | UML_ROLE=lead .claude/hooks/git-guard.py
"""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402
from secret_search import KEY_FILES  # noqa: E402

REMOTE = re.compile(r"^(origin(/.*)?|.*@\{(u|upstream)\}|FETCH_HEAD)$")
FORBIDDEN = re.compile(rf"(^|/)(Library|Temp|node_modules)/|{KEY_FILES.pattern}")
GIT_ENV = re.compile(r"(?:^|[\s;&|(])GIT_(?:CONFIG\w*|DIR|WORK_TREE)=")  # settings and folders of git past its flags
MARKER = re.compile(r"^\+(<{7}|>{7}) ", re.M)
SOURCE = re.compile(r"remote\.origin\.(?:(?:push)?url|fetch)(?:=|$)|url\..*\.(?:push)?insteadof(?:=|$)", re.I)  # where origin leads
COMMIT_VALUE = "mFCct"  # short flags of `git commit` that take a value


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=10).stdout


def parse(argv: list[str], cwd: Path):
    """(subcommand, its args, repo, hooks path overridden) of a git call, or None."""
    if os.path.basename(argv[0]) != "git":
        return None
    repo, hooks, i = cwd, False, 1
    while i < len(argv) and argv[i].startswith("-"):
        hooks = hooks or argv[i].lower().startswith("--config-env=core.hookspath")
        if argv[i] in ("-C", "-c", "--config-env", "--git-dir", "--work-tree") and i + 1 < len(argv):
            if argv[i] == "-C":
                repo = repo / os.path.expanduser(argv[i + 1])
            hooks = hooks or (argv[i] in ("-c", "--config-env") and argv[i + 1].lower().startswith("core.hookspath"))
            i += 1
        i += 1
    return (argv[i], argv[i + 1:], repo, hooks) if i < len(argv) else None


def short_flags(args: list[str], takes_value: str = "") -> set[str]:
    """Letters of -abc clusters; letters after a flag that takes a value are its value."""
    out = set()
    for a in args:
        if re.match(r"^-[A-Za-z]", a):
            for ch in a[1:]:
                out.add(ch)
                if ch in takes_value:
                    break
    return out


def push_problem(args: list[str]) -> str | None:
    if any(a.startswith(("--force", "--mirror")) for a in args) or "f" in short_flags(args, "o"):
        return "do not force-push, it erases the work of others: `git pull --rebase`, then a plain push"
    refs = [a for a in args if not a.startswith("-")][1:]
    if any(r.startswith("+") for r in refs):
        return "do not push `+branch`, it is a force-push: `git pull --rebase`, then a plain push"
    delete = "--delete" in args or "d" in short_flags(args, "o")
    if any(r.removeprefix("refs/heads/") == "main" and delete or r in (":main", ":refs/heads/main") for r in refs):
        return "deleting main on origin is forbidden"
    return None


def same_branch(spec: str, remote: str) -> bool:
    """main:refs/remotes/origin/main — the branch keeps its name; a spec that leads elsewhere is not about remote refs."""
    src, colon, dst = spec.lstrip("+").rpartition(":")
    to = re.match(r"(?:refs/)?(?:remotes/)?origin/(.+)|(?:refs/)?remotes/([^/]+/.+)", dst)
    if not colon or not to:
        return True
    full = to[2] or f"origin/{to[1]}"
    return full == f"{remote}/{src.removeprefix('refs/heads/')}"


def moves_main(sub: str, args: list[str]) -> bool:
    """What is on origin/main becomes known only from origin."""
    args = hooklib.no_redirects(args)
    words = [a for a in args if not a.startswith("-")]
    if sub == "update-ref":
        return "--stdin" in args or any("refs/remotes/" in a for a in words)
    if sub == "symbolic-ref":
        return any("refs/remotes/" in a for a in words) and (len(words) > 1 or bool({"-d", "--delete"} & set(args)))
    if sub == "branch":
        letters = short_flags(args)
        return "origin/main" in words and bool(letters & {"r"} or "--remotes" in args) and bool(letters & {"d", "D"} or "--delete" in args)
    if sub in ("fetch", "pull") and any(a.startswith("--refmap") for a in args):
        return True
    if sub in ("fetch", "pull", "push"):
        words = [a for a in words if not a.isdigit()]  # --depth 1
        return not all(same_branch(a, words[0] if sub != "push" else "") for a in words[1:])
    if sub == "remote":
        return words[:1] and words[0] in ("set-url", "remove", "rm", "rename") and "origin" in words
    if sub == "config":
        at = next((i for i, a in enumerate(words) if SOURCE.match(a)), None)
        reads = any(a.startswith(("--get", "--list", "-l")) for a in args) or words[:1] in (["get"], ["list"])
        drops = any(a.startswith(("--unset", "--remove", "--rename")) for a in args) or words[:1] in (["unset"], ["remove-section"], ["rename-section"])
        return not reads and ((at is not None and (at + 1 < len(words) or drops)) or (drops and "remote.origin" in words))
    return False


GH = {"pr": {"view", "list", "diff", "checks", "status"}, "run": {"view", "list", "watch", "download"},
      "issue": {"view", "list", "create", "comment", "edit", "status"}, "repo": {"view", "list"}, "release": {"view", "list"}, "auth": {"status"},
      "workflow": {"view", "list"}, "label": {"list"}, "search": None, "status": None, "browse": None, "version": None, "help": None}
API_READS = re.compile(r"(?:-H|--header=)(?:Accept|X-GitHub-Api-Version):.*|-i|--include|--paginate|--slurp|--silent|--verbose|-XGET|--method=GET|(?:-q|--jq|-t|--template|--cache|--hostname)(?:=.*)?")
WRITES = ("commit", "am", "cherry-pick", "merge", "rebase", "revert", "push")


def api_reads(args: list[str]) -> bool:
    """`gh api` with nothing but the known flags of reading."""
    after = dict(enumerate(args[1:]))
    asks = [a for i, a in enumerate(args) if not (a in ("-X", "--method") and after.get(i) == "GET"
                                                  or a in ("-H", "--header") and re.match(r"(?:Accept|X-GitHub-Api-Version):", after.get(i, "")))]
    return "graphql" not in args and all(API_READS.fullmatch(a) for a in asks if a.startswith("-"))


def gh_problem(args: list[str], guest: bool = False) -> str | None:
    """What `gh` may do in a run of another repository: look; issues may be written."""
    words = [a for i, a in enumerate(args) if not a.startswith("-") and not (i and args[i - 1] in ("-R", "--repo"))]
    group, verb = (words + ["", ""])[:2]
    if not words or (group == "api" and api_reads(args)):
        return None
    if guest and group == "issue" and verb in ("create", "comment", "edit"):
        return "do not write issues or comments in a foreign repository: put the text in the report, a person sends it"
    if group in GH and (GH[group] is None or verb in GH[group]):
        return None
    return f"`gh {group} {verb}` is closed: only `dispatch merge` merges into main, the rest changes the repository past the checks"


def hidden_commands(sub: str, args: list[str]) -> list[str]:
    """Commands that git itself would run: every rebase --exec, submodule foreach, bisect run."""
    if sub == "rebase":
        found = [(i, m[1] or m[2]) for i, a in enumerate(args) if (m := re.fullmatch(r"--exec(?:=(.*))?|-[a-z]*x(.*)", a, re.S))]
        return [own or " ".join(args[i + 1:i + 2]) for i, own in found]
    lead = {"submodule": "foreach", "bisect": "run"}.get(sub)
    return [" ".join(a for a in args[args.index(lead) + 1:] if a != "--recursive")] if lead in args else []


def foreign_call(argv: list[str], sub: str, args: list[str], data: dict) -> str | None:
    """Ways around the names of commands. Catches slips; a determined agent is stopped only by the rules of the server."""
    before = argv[1:len(argv) - len(args) - 1]
    if any(re.match(r"(?:--config-env=)?alias\.", a, re.I) for a in (*before, *(args if sub == "config" else []))):
        return "git aliases hide what runs: write the whole command"
    if sub in ("send-pack", "http-push") or (sub == "subtree" and "push" in args):
        return "only `dispatch merge` merges into the project's repository"
    if sub in WRITES and any(a.startswith(("--git-dir", "--work-tree")) for a in before):
        return "name the repository with `git -C <folder>`: with --git-dir it is not clear where the commit goes"
    return next(filter(None, (decide({**data, "tool_input": {"command": c}}) for c in hidden_commands(sub, args) if c)), None)


def foreign_problem(sub: str, args: list[str], repo: Path, env) -> str | None:
    """A run of another repository: commits stay in its copy, a push goes to its own branch."""
    own, here = Path(os.path.realpath(env["UML_REPO"])), Path(os.path.realpath(repo))
    if sub in WRITES and sub != "push" and here != own and own not in here.parents:
        temp = [Path(os.path.realpath(t)) for t in (tempfile.gettempdir(), "/tmp")]
        if not any(t in here.parents for t in temp):
            return f"commit only in {own} in this run: `git -C {own} …`. The other folders of the copy are for reading"
    if sub == "push" and env.get("UML_BRANCH"):
        return "only `dispatch merge` pushes to this repository: checks first, then the branch"
    if sub == "push":
        remote, *refs = [a for a in hooklib.no_redirects(args) if not a.startswith("-")] or [""]
        mine = f"wt/{env.get('UML_RUN')}"
        ends = [r.rpartition(":")[2].removeprefix("refs/heads/") for r in refs]
        wide = {"--all", "--branches", "--tags", "--follow-tags", "--delete", "--prune"} & set(args) or "d" in short_flags(args, "o")
        if wide or remote != "origin" or not refs or any(e != mine for e in ends):
            return f"only `dispatch merge` merges into main of this repository; your own branch: `git -C {own} push origin HEAD:{mine}`"
    return None


def commit_problem(args: list[str], repo: Path, added: list[str]) -> str | None:
    """What this commit would take: the index, plus `git add` of the same line and `commit -a`."""
    everything = "a" in short_flags(args, COMMIT_VALUE) or "--all" in args
    names = git(repo, "diff", "--cached", "--name-only", "--diff-filter=d").splitlines()
    text = git(repo, "diff", "--cached", "-U0")
    if added or everything:
        paths = [] if everything else ["--", *[a for a in added if not a.startswith("-")]]
        names += git(repo, "diff", "--name-only", "--diff-filter=d", *paths).splitlines()
        names += [a for a in added if not a.startswith("-")]
        if added:
            names += git(repo, "ls-files", "--others", "--exclude-standard", *paths).splitlines()
        text += "\n" + git(repo, "diff", "-U0", *paths)
    bad = sorted({n for n in names if FORBIDDEN.search(n + "/" if (repo / n).is_dir() else n)})
    if bad:
        return f"the commit has {', '.join(bad[:5])}: a cache, dependencies or a key. Take it out: `git restore --staged <path>`"
    if MARKER.search(text):
        return "the commit has conflict markers (<<<<<<<, >>>>>>>): resolve the conflict first"
    return None


def decide(data: dict) -> str | None:
    calls = hooklib.bash_commands(hooklib.with_values(data))
    names = {os.path.basename(argv[0]) for argv, _ in calls}
    if not {"git", "gh"} & names or not hooklib.role(data):
        return None
    if "git" in names and GIT_ENV.search(hooklib.strip_heredocs(data["tool_input"]["command"])):
        return "do not set GIT_CONFIG…, GIT_DIR or GIT_WORK_TREE to change git's settings or folder: write `git -C <folder> …`"
    foreign = os.environ.get("UML_REPO") and os.environ.get("UML_ROLE")
    research = hooklib.role(data) == "research"
    added = []
    for argv, cwd in calls:
        if foreign and os.path.basename(argv[0]) == "gh" and (why := gh_problem(argv[1:], bool(os.environ.get("UML_BRANCH")))):
            return why
        call = parse(argv, cwd)
        if not call:
            continue
        sub, args, repo, hooks = call
        if research and sub in ("commit", "push", "merge", "rebase", "am", "cherry-pick"):
            return "a researcher must not commit or merge: put everything in the report"
        flags = args[: args.index("--")] if "--" in args else args
        if hooks or (sub in ("commit", "push", "merge", "rebase", "am") and "--no-verify" in flags) \
                or (sub == "commit" and "n" in short_flags(flags, COMMIT_VALUE)):
            return "do not bypass git checks (--no-verify, core.hooksPath): fix what they complain about"
        if moves_main(sub, args) or any(
                SOURCE.match(b.removeprefix("--config-env=")) for a, b in zip(argv, argv[1:argv.index(sub)]) if a in ("-c", "--config-env") or b.startswith("--config-env=")):
            return "do not move origin/main yourself, only origin does: cards and publishing places are read from it. Update: `git fetch origin`"
        if sub == "push" and (why := push_problem(flags)):
            return why
        if foreign and (why := foreign_call(argv, sub, args, data) or foreign_problem(sub, args, repo, os.environ)):
            return why
        if sub == "reset" and "--hard" in flags and any(REMOTE.match(a) for a in flags):
            return "`reset --hard origin` erases commits and changes: `git pull --rebase` or a separate `git revert`"
        if sub == "add":
            added += args
        if sub == "commit" and (why := commit_problem(flags, repo, added)):
            return why
    return None


if __name__ == "__main__":
    sys.exit(hooklib.run_hook("git-guard", decide))
