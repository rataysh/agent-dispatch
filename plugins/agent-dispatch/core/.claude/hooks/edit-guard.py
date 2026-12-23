#!/usr/bin/env python3
"""PreToolUse(Write|Edit|MultiEdit|NotebookEdit|Bash) hook — the dispatcher chat does not edit projects.

Why: the dispatcher starts leads; editing a project itself fills its context and
collides with them. In the chat of dispatcher.json a change inside ``projects/**`` is denied, except the
card ``projects/<project>/PROJECT.md`` and the backlog ``projects/<project>/docs/backlog.md``. The same holds for
projects of other repositories (repos.json): in their main copies and in the copies of runs, and for ordinary folders:
there a lead starts with a snapshot, an edit from here would have no way back. In those two a Bash command that plainly writes
(``>``, sed -i, rm, mv, cp…) is denied too. Its subagents
(``agent_id`` in the event), launched agents (UML_ROLE) and ordinary chats pass. An error here is a refusal for the dispatcher.
"""
import fnmatch
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402

ALLOWED = re.compile(r"(?:projects/[^/]+|repos/[^/]+(?:/[^/]+)*)/(PROJECT|docs/backlog)\.md")
TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")


NOT_HERE = ("do not edit {}: it is the lead's work (`dispatch send <run>` or `dispatch start`). The dispatcher may write only "
            "projects/<project>/PROJECT.md and projects/<project>/docs/backlog.md in its own folder")
GUESTS = "guests/"  # a repository we are guests in: its card and backlog are in projects/<project>/ of the workshop, nothing there is ours


def inner(path: Path, folder: Path) -> str:
    return path.relative_to(folder).as_posix() if folder in path.parents else ""


def listed(path: Path, whole: bool = False) -> str | None:
    """repos/<name>/… for a file in the main copy of a repository of repos.json (or the copy itself), folders/<name>/… in an ordinary folder.
    whole — what holds such a folder counts too: `rm -rf` of its parent."""
    import engine
    import plain
    import repos
    own = (engine.info(hooklib.HUB) or {}).get("home")  # the person's own folder, if it is a repository too: its texts are the dispatcher's work
    try:
        homes, folders = repos.table(hooklib.HUB).values(), plain.table(hooklib.HUB)
    except repos.Broken:  # a damaged list opens nothing in the workshop itself
        return None
    def takes(folder: Path) -> bool:
        return folder in (path, *path.parents) or (whole and any(fnmatch.fnmatchcase(str(p), str(path)) for p in (folder, *folder.parents)))

    guests = {home.repo for home in homes if home.guest}
    for home in homes:
        near = [(name, n.clone) for name, n in home.read.items() if isinstance(n, repos.Neighbour)]
        for name, clone in [(home.repo, home.clone), *near]:
            if takes(clone := Path(os.path.realpath(clone))) and not (own and clone == Path(os.path.realpath(own))):
                return f"{GUESTS if name in guests else repos.MOUNT + '/'}{name}/{inner(path, clone)}"
    for name, folder in folders.items():
        if takes(folder := Path(os.path.realpath(folder))) and not (own and folder == Path(os.path.realpath(own))):
            return f"folders/{name}/{inner(path, folder)}"
    return None


def by_bash(data: dict) -> str | None:
    """The first file in somebody's repository or folder that a Bash command writes."""
    for argv, cwd in hooklib.bash_commands(hooklib.with_values(data)):
        name, words = os.path.basename(argv[0]), hooklib.writes_to(argv)
        for i, word in enumerate(words):
            moved = name == "mv" and (i > 0 if any(re.match(r"-[A-Za-z]*t|--target-d", a) for a in argv[1:]) else i < len(words) - 1)
            gone = name == "rm" or moved  # with everything in it
            rel = listed(Path(os.path.realpath(cwd / os.path.expanduser(os.path.expandvars(word)))), gone)
            if rel and not ALLOWED.fullmatch(rel):
                return rel
    return None


def decide(data: dict) -> str | None:
    if data.get("tool_name") not in (*TOOLS, "Bash") or data.get("agent_id") or hooklib.role(data) != "dispatcher":
        return None
    if data["tool_name"] == "Bash":
        rel = by_bash(data)
        return NOT_HERE.format(rel) if rel else None
    path = hooklib.edit_path(data)
    rel = (listed(path) or hooklib.hub_relative(path)) if path else None
    if not rel or not rel.startswith(("projects/", "repos/", "folders/", GUESTS)) or ALLOWED.fullmatch(rel):
        return None
    return NOT_HERE.format(rel)


if __name__ == "__main__":
    sys.exit(hooklib.run_hook("edit-guard", decide))
