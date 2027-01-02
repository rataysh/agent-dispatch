"""Files outside its copy that an agent may write or read, by name and never by folder: agents.py opens them in the sandboxes."""
from __future__ import annotations

import os
from pathlib import Path

from closed_places import named_in


def report_of(run: dict) -> str:
    return str(Path(run["status_file"]).parent.parent / "reports" / f"{run['run_id']}.md")


def own_files(run: dict) -> list[str]:
    """Files outside the copy that the agent writes itself."""
    out = [run["status_file"]]
    if run["role"] == "research":
        return out + [run["report"], str(Path(run["report"]).with_name(f"{run['run_id']}-sources.md"))]  # the list of sources: tools/fetch writes it
    return out + [str(Path(run["status_file"]).parent.parent / "plans" / f"{run['run_id']}.md"), report_of(run)]


def git_store(run: dict) -> tuple[Path, Path] | None:
    """(the git folder of this copy, the shared .git) or None for the main copy."""
    link = Path(run.get("repo_copy") or run["worktree"]) / ".git"
    if not link.is_file():
        return None
    own = Path(os.path.normpath(link.parent / link.read_text().removeprefix("gitdir:").strip()))  # git 2.48+ may write it relative
    return own, own.parent.parent


def git_dirs(run: dict) -> list[str]:
    """Where `git commit` writes in a separate copy: its index, objects and the wt/ branches. Git hooks and settings are closed."""
    store = git_store(run)
    if run["role"] == "research" or run.get("plain") or not store:  # the main copy: we do not open the whole .git
        return []
    own, common = store
    return [str(own), *(str(common / d) for d in ("objects", "refs/heads/wt", "logs/refs/heads/wt"))]


def readable(run: dict) -> list[str]:
    """What a researcher of Antigravity may read: its copy with the git data of the project, its brief, its own files. Not the state folder: other agents' reports are there, and only those the task names are open."""
    store = git_store(run) if not run.get("disposable") else None
    state = Path(run["brief"]).parent.parent
    own = own_files(run)
    named = [p for p in named_in(Path(run["brief"]), state) if Path(p).parent in (state / "reports", state / "problems") and p not in own]
    return [run["worktree"], run["brief"], *own, *named, *([str(store[1])] if store else [])]
