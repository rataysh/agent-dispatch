"""The run's branch on top of fresh origin/main before the checks: a rebase, or for a branch with merges — one ready tree."""
from __future__ import annotations

MAIN = "refs/remotes/origin/main"  # the full name: a tag or a branch would catch the short one
HOW = ("in the copy: `git merge {}`, rebuild what is built (dist/), commit and repeat `dispatch merge` — "
       "what is resolved does not conflict again; no new branch is needed")


def short(trunk: str) -> str:
    return trunk.removeprefix("refs/remotes/")


def guest(sh, wt, trunk: str, remote: str) -> str:
    """'' — the guest's branch is ready to send. What was sent is not rewritten: the pull request may already have answers to it.

    Commits stay as they are (that repository sets their form); only what nobody has seen goes on top of the main branch."""
    code, seen, err = sh.git(wt, "ls-remote", "--heads", "origin", f"refs/heads/{remote}")
    if code != 0:
        return f"git ls-remote: {err.strip()[:200]}"
    if seen.strip():
        code, _, err = sh.git(wt, "fetch", "origin", f"+refs/heads/{remote}:refs/remotes/origin/{remote}")
        if code != 0 or sh.git(wt, "merge-base", "--is-ancestor", f"refs/remotes/origin/{remote}", "HEAD")[0] != 0:
            return (f"origin/{remote} has commits that are not in the branch, and what was sent must not be rewritten — in the copy: "
                    f"`git merge origin/{remote}` and repeat `dispatch merge` {err.strip()[:200]}").strip()
        return ""
    if sh.git(wt, "rev-list", "--merges", f"{trunk}..HEAD")[1].strip():
        return ""
    return put(sh, wt, trunk)


def put(sh, wt, trunk: str = MAIN, persons: bool = False) -> str:
    """'' — the branch stands on origin/main; otherwise the reason of the refusal, the branch is as before.

    A rebase drops merge commits together with the conflicts resolved in them, and the built dist/ stumbles again.
    Such a branch moves as a whole: the same file tree in one commit. That is what the gates and checks look at.
    persons — wt is the person's own folder: git must not carry files after a renamed folder to paths main_copy.in_the_way has not looked at."""
    code, merges, err = sh.git(wt, "rev-list", "--merges", f"{trunk}..HEAD")
    if code != 0:
        return f"git rev-list: {err.strip()}"
    code, _, err = sh.git(wt, "merge-base", "--is-ancestor", trunk, "HEAD")
    if code not in (0, 1):
        return f"git merge-base: {err.strip()}"
    if code == 0:  # main is already inside: no file changes
        return squash(sh, wt, trunk) if merges.strip() else ""
    how = ("merge", "--no-edit") if merges.strip() else ("rebase",)
    code, out, err = sh.git(wt, *(("-c", "merge.directoryRenames=false") if persons else ()), *how, trunk)
    if code != 0:
        sh.git(wt, how[0], "--abort")
        return f"conflict when rebasing onto {short(trunk)}: {' '.join((out + err).split())[:300]}. What to do — {HOW.format(short(trunk))}"
    return squash(sh, wt, trunk) if merges.strip() else ""


def squash(sh, wt, trunk: str) -> str:
    _, ahead, _ = sh.git(wt, "diff", "--name-only", trunk, "HEAD")
    code, sha, err = sh.git(wt, "commit-tree", "HEAD^{tree}", "-p", trunk, "-m", message(sh, wt, trunk)) if ahead.strip() \
        else sh.git(wt, "rev-parse", trunk)
    if code == 0:
        code, _, err = sh.git(wt, "reset", "--soft", sha.strip())  # the same tree: files do not change
    return "" if code == 0 else f"the branch did not fold into one commit: {err.strip()}"


def message(sh, wt, trunk: str) -> str:
    """The first commit is the title, the others are lines; co-author lines go last, each once."""
    _, out, _ = sh.git(wt, "log", "--no-merges", "--reverse", "--format=%B%x00", f"{trunk}..HEAD")
    texts = [t.strip() for t in out.split("\0") if t.strip()] or ["merge with main"]
    trailers = dict.fromkeys(line for t in texts for line in t.splitlines() if line.startswith("Co-Authored-By:"))
    first = "\n".join(line for line in texts[0].splitlines() if line not in trailers).strip()
    rest = [f"- {t.splitlines()[0]}" for t in texts[1:]]
    return "\n\n".join(filter(None, [first, "\n".join(rest), "\n".join(trailers)]))
