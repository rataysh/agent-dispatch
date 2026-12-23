#!/usr/bin/env python3
"""PreToolUse(Write|Edit|MultiEdit|NotebookEdit) hook — the dispatcher chat does not edit projects.

Why: the dispatcher starts leads; editing a project itself fills its context and
collides with them. In the chat of dispatcher.json a change inside ``projects/**`` is denied, except the
card ``projects/<project>/PROJECT.md`` and the backlog ``projects/<project>/docs/backlog.md``. The same holds for
projects of other repositories (repos.json): in their main copies and in the copies of runs, and for ordinary folders:
there a lead starts with a snapshot, an edit from here would have no way back. Its subagents
(``agent_id`` in the event), launched agents (UML_ROLE) and ordinary chats pass. Errors pass.
"""
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402

ALLOWED = re.compile(r"(?:projects/[^/]+|repos/[^/]+(?:/[^/]+)*)/(PROJECT|docs/backlog)\.md")
TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")


GUESTS = "guests/"  # a repository we are guests in: its card and backlog are in projects/<project>/ of the workshop, nothing there is ours


def listed(path: Path) -> str | None:
    """repos/<name>/… for a file in the main copy of a repository of repos.json, folders/<name>/… in an ordinary folder."""
    import engine
    import plain
    import repos
    own = (engine.info(hooklib.HUB) or {}).get("home")  # the person's own folder, if it is a repository too: its texts are the dispatcher's work
    try:
        homes, folders = repos.table(hooklib.HUB).values(), plain.table(hooklib.HUB)
    except repos.Broken:  # a damaged list opens nothing in the workshop itself
        return None
    guests = {home.repo for home in homes if home.guest}
    for home in homes:
        near = [(name, n.clone) for name, n in home.read.items() if isinstance(n, repos.Neighbour)]
        for name, clone in [(home.repo, home.clone), *near]:
            if (clone := Path(os.path.realpath(clone))) in path.parents and not (own and clone == Path(os.path.realpath(own))):
                return f"{GUESTS if name in guests else repos.MOUNT + '/'}{name}/{path.relative_to(clone).as_posix()}"
    for name, folder in folders.items():
        if (folder := Path(os.path.realpath(folder))) in path.parents and not (own and folder == Path(os.path.realpath(own))):
            return f"folders/{name}/{path.relative_to(folder).as_posix()}"
    return None


def decide(data: dict) -> str | None:
    if data.get("tool_name") not in TOOLS or data.get("agent_id") or hooklib.role(data) != "dispatcher":
        return None
    path = hooklib.edit_path(data)
    rel = (listed(path) or hooklib.hub_relative(path)) if path else None
    if not rel or not rel.startswith(("projects/", "repos/", "folders/", GUESTS)) or ALLOWED.fullmatch(rel):
        return None
    return (f"do not edit {rel}: it is the lead's work (`dispatch send <run>` or `dispatch start`). The dispatcher may write only "
            "projects/<project>/PROJECT.md and projects/<project>/docs/backlog.md in its own folder")


if __name__ == "__main__":
    sys.exit(hooklib.run_hook("edit-guard", decide))
