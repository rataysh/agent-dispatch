#!/usr/bin/env python3
"""PreToolUse(Bash) hook — no commit on a branch that lacks someone's commits from its upstream.

Such a commit stands on an old base: the push is refused, and the work has to be redone. Every ``git commit`` of the line is
checked in the repository where it will run (``cd``, ``-C``, ``--git-dir`` are followed). Not a lag:
- copies of the branch's own commits left on the upstream by a rebase;
- a merge under way that brings the upstream in;
- ``git pull … && git commit`` in one repository, joined only by ``&&`` and without ``$(…)`` between: no commit follows a failed pull.
No upstream, detached HEAD, no network, no answer in time — the commit passes.
The command in the refusal must not cost a file: a pull, a rebase and a real merge write over a file git ignores, and it may be the only copy.
So local files in the way are named instead of a command, and the command brings in exactly the commit they were compared with.
"""
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402

WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env", "--super-prefix"}
TEXT_NEXT = re.compile(r"-[A-Za-z]*[mFCct]|--(?:message|file|author|date|template|reuse-message|reedit-message|fixup|squash|trailer|cleanup)")


def git(repo: list[str], *args: str) -> str:
    """Output of git in this repository; no answer — an exception."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    return subprocess.run(["git", *repo, *args], check=True, capture_output=True, text=True, timeout=20, env=env).stdout.strip()


def call_of(argv: list[str], cwd: Path) -> tuple[list[str], str, list[str]] | None:
    """(options that lead git to its repository, subcommand, its words); not git — None."""
    if os.path.basename(argv[0]) != "git":
        return None
    repo, i = ["-C", str(cwd)], 1
    while i < len(argv) and argv[i].startswith("-"):
        name, eq, value = argv[i].partition("=")
        if name in WITH_VALUE and not eq:
            i += 1
            value = argv[i] if i < len(argv) else ""
        if name == "-C":
            repo += ["-C", os.path.expanduser(value)]
        elif name in ("--git-dir", "--work-tree"):
            repo.append(f"{name}={value}")
        i += 1
    return repo, argv[i] if i < len(argv) else "", argv[i + 1:]


def only_tries(args: list[str]) -> bool:
    """``git commit --dry-run``; the same words as a message or a path do not count."""
    for i, a in enumerate(args):
        if a == "--":
            return False
        if a == "--dry-run" and not (i and TEXT_NEXT.fullmatch(args[i - 1])):
            return True
    return False


def place(repo: list[str]) -> str:
    """The same for every folder of one copy."""
    try:
        return git(repo, "rev-parse", "--show-toplevel")
    except Exception:  # noqa: BLE001  not a repository
        return repr(repo)


def commits(data: dict) -> list[list[str]]:
    """Repositories of the commits of this line, except those a pull has just brought up to date."""
    data = hooklib.with_values(data)
    cmd = (data.get("tool_input") or {}).get("command")
    if data.get("tool_name") != "Bash" or not isinstance(cmd, str):
        return []
    found, fresh = [], []
    for argv, cwd in hooklib.linked(cmd, data.get("cwd") or os.getcwd()):
        if argv == [hooklib.CUT]:
            fresh = []
        elif call := call_of(argv, cwd):
            repo, name, args = call
            if name == "pull" and all(a.startswith("-") for a in hooklib.no_redirects(args)) and "--dry-run" not in args:
                fresh.append(place(repo))
            elif name in ("switch", "checkout"):
                fresh = []  # another branch may lag
            elif name == "commit" and repo not in found and not only_tries(args) and not (fresh and place(repo) in fresh):
                found.append(repo)
    return found


def catching_up(repo: list[str], upstream: str) -> bool:
    """A merge that is being finished already contains the upstream."""
    try:
        git(repo, "merge-base", "--is-ancestor", upstream, "MERGE_HEAD")
        return True
    except Exception:  # noqa: BLE001  no merge, or it brings something else
        return False


def lag(repo: list[str]) -> tuple[str, str, int]:
    """(branch, upstream, how many commits of others the branch lacks)."""
    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    upstream = git(repo, "rev-parse", "--abbrev-ref", "@{upstream}")
    git(repo, "fetch", "--quiet")
    behind = int(git(repo, "rev-list", "--count", f"HEAD..{upstream}"))
    if behind:
        try:
            behind = int(git(repo, "rev-list", "--count", "--cherry-pick", "--right-only", f"HEAD...{upstream}"))
        except Exception:  # noqa: BLE001  the plain count is good enough
            pass
    return branch, upstream, behind


def what_to_do(repo: list[str], upstream: str) -> str:
    import main_copy
    look = "look which files git ignores here (`git status --ignored`), move away those the server has too, then bring its commits in and repeat the commit"
    if any(a.startswith(("--git-dir", "--work-tree")) for a in repo):
        return look
    try:
        import dispatch_core as core
        top, tip = git(repo, "rev-parse", "--show-toplevel"), git(repo, "rev-parse", f"{upstream}^{{commit}}")
        lost = main_copy.in_the_way(core.Shell(), top, tip)
    except Exception:  # noqa: BLE001  not known what is in the way — no command that could write over it
        return look
    if lost:
        return (f"First move away {', '.join(map(main_copy.git_names.shown, lost[:5]))}{f' and {len(lost) - 5} more' if len(lost) > 5 else ''}: git does not have what lies here "
                "and would write over it. Then repeat the commit")
    # directoryRenames: git must not move a new file to a place nobody has looked at
    return f"Catch up and repeat the commit: {shlex.join(['git', *repo, '-c', 'merge.directoryRenames=false', 'rebase', '--autostash', tip])}"


def decide(data: dict) -> str | None:
    for repo in commits(data):
        try:
            branch, upstream, behind = lag(repo)
        except Exception:  # noqa: BLE001  no repository, upstream or network: nothing to compare with
            continue
        if behind and not catching_up(repo, upstream):
            return (f"commit stopped, the base is old: {branch} is {behind} commit(s) behind {upstream}, the push would be rejected. "
                    + what_to_do(repo, upstream))
    return None


def main() -> int:
    return hooklib.run_hook("git-behind-guard", decide)


if __name__ == "__main__":
    sys.exit(main())
