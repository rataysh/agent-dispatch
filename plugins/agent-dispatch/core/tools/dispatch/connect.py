"""`dispatch connect <folder>`: the person's project gets a row in repos.json and a card in the personal folder (engine.py).

A repository with a server — we are a guest in it by default: work leaves as a branch, nothing of ours is added.
An ordinary folder, or git without a server — one agent at a time, a snapshot before the work (plain.py).
Only the personal folder is written; the project is not touched.
"""
from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

import address
import engine
import gates
import plain
import repos
import switch
import trust
import workshop


CARD = "the first lines: `---`, `publish: none`, `checks: <the command that tests the project>`, `---`"


class Refused(Exception):
    """A clear reason; nothing is written."""


def out(folder: Path, *args: str) -> str:
    done = repos.git(folder, *args)
    return done.stdout.strip() if done.returncode == 0 else ""


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def trunk(clone: Path) -> str:
    named = out(clone, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").removeprefix("origin/")
    if named:
        return named
    have = [b for b in ("main", "master") if out(clone, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{b}")]
    if not have:
        raise Refused(f"{clone}: it is not clear which branch is the main one: `git -C {shlex.quote(str(clone))} remote set-head origin --auto`, then repeat")
    return have[0]


def programs(clone: Path) -> list[str]:
    """Whose agents may see the code: Claude, and Codex if the person has already opened this repository there or works in it."""
    return ["claude", *(["codex"] if trust.in_codex(clone) or trust.program() == "codex" else [])]


def card(name: str, checks: str | None, note: str) -> str:
    value = "none" if checks in (None, "none") else json.dumps(checks, ensure_ascii=False)
    return f"---\npublish: none\nchecks: {value}\n---\n# {name}\n\n{note}\n"


def connect(paths, folder: str, name: str | None = None, own: bool = False, checks: str | None = None) -> list[str]:
    main = workshop.main_copy(paths.hub)
    data = engine.info(main)
    if not data:
        raise Refused(f"this workshop is a repository of its own: write the project in {repos.FILE} (tools/dispatch/README.md)")
    if switch.off(paths.state):
        raise Refused(switch.HOW)
    if checks and re.search(r"[\x00-\x1f\x7f]", checks):
        raise Refused("--checks is one line: join commands with && or put them into a script of the project")
    path, home = plain.real(folder), Path(data["home"])
    name = name or slug(path.name)
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", name) or name == "hub":
        raise Refused("a short name for the project is needed, Latin letters, digits, dash: --name my-site")
    table = json.loads((home / repos.FILE).read_text(encoding="utf-8")) if (home / repos.FILE).is_file() else {}
    if any(name in table.get(part, {}) for part in ("projects", "folders")):
        raise Refused(f"project {name} is already in {home / repos.FILE}: change its row there, or give another --name")
    try:
        plain.require_fit(path, paths.state, home, workshop.copies_dir(hub=main))
    except plain.Refused as e:
        raise Refused(str(e)) from e
    top = out(path, "rev-parse", "--show-toplevel")
    url = out(Path(top), "config", "--get", "remote.origin.url") if top else ""
    if why := address.refusal(url):
        raise Refused(f"{top}: {why}")
    if url and (why := gates.old_git(out(Path(top), "--version"))):  # `merge` would refuse, after all the work
        raise Refused(why)
    if url and (len(out(Path(top), "config", "--get-all", "remote.origin.url").splitlines()) > 1 or out(Path(top), "config", "--get-all", "remote.origin.pushurl")):
        raise Refused(f"{top}: origin has one more address, for sending: work would go to a place nobody has named. It is not shown here, there may be a key in it. "
                      f"See `git -C {shlex.quote(top)} remote get-url --push --all origin`; leave one address for both (`git config --unset-all remote.origin.pushurl`) and repeat")
    said, program = [f"connected: {name} — {path}"], trust.program()
    if url:
        clone = Path(top)
        if not (clone / ".git").is_dir():
            raise Refused(f"{clone} is an extra working copy of a repository: connect its main copy")
        repo = next((r for r, row in table.get("repos", {}).items() if plain.real(row.get("clone", "/nonexistent")) == clone), None)
        if repo is None:
            repo = next(n for n in (slug(clone.name), name, f"{name}-repo") if n not in ("", "hub", *table.get("repos", {})))
            main_branch = trunk(clone)
            table.setdefault("repos", {})[repo] = {"url": url, "clone": str(clone), **({"main": main_branch} if main_branch != "main" else {}),
                                                   **({"hygiene": False} if own else {"guest": True, "agents": programs(clone)})}
        elif own == bool(table["repos"][repo].get("guest")):  # one repository is connected in one way, for all its projects
            raise Refused(f"{repo} is already connected " + ("as a repository we are a guest in: finished work leaves as a branch. Repeat without --own, or change its row in "
                          if own else "as the person's own: finished work goes straight into its main branch. If the person agrees to that for this folder too, repeat with "
                          "--own; or change its row in ") + str(home / repos.FILE))
        table.setdefault("projects", {})[name] = {"repo": repo, "folder": path.relative_to(clone).as_posix()}
        if own:
            if checks:
                raise Refused(f"--checks does not go with a repository of the person's own: the command is in its PROJECT.md, line `checks`, committed and pushed ({CARD})")
            row = repos.parse(json.dumps(table), main.parent)[name]
            there = repos.show(row, row.card) is not None
            said.append("a repository of the person's own: agents work in separate copies, `dispatch merge` sends finished work straight into its main branch")
            said.append(f"its card is {row.card} in that repository" + ("" if there else f". It is NOT there yet, nothing starts without it: add it, commit and push ({CARD})"))
        else:
            said.append("a repository with a server: agents work in separate copies, `dispatch merge` sends a branch, the person merges it")
        ready = trust.missing(clone, program)
    else:
        if own:
            raise Refused("--own is for a git repository with a server (a remote named origin); this is an ordinary folder")
        table.setdefault("folders", {})[name] = {"path": str(path)}
        said.append(("git without a remote named origin, so it is treated as an ordinary folder" if top else "an ordinary folder")
                    + ": agents change the files right here, one at a time, a snapshot before the work, `dispatch undo <run>` brings it back")
        ready = trust.missing(path, program)
    text = json.dumps(table, ensure_ascii=False, indent=2) + "\n"
    repos.parse(text, main.parent)  # a row the core cannot read is not written
    if switch.off(paths.state):  # switched off meanwhile; nothing is written yet
        raise Refused(switch.HOW)
    if not own:
        at = home / "projects" / name / "PROJECT.md"
        if not at.exists():
            engine.put(at, card(name, checks, "What this project is, in a line or two.").encode())
        said.append(f"card: {at}" + ("" if checks else ". There is no check yet: put the command that tests the project into `checks`"))
    engine.put(home / repos.FILE, text.encode())
    engine.sync(main)
    return said + ([f"left to do (for {'Codex' if program == 'codex' else 'Claude'} agents): the folder {ready}"] if ready else [])
