"""Projects from other repositories: the list `repos.json` in the workshop's root. No file or no line — as before, `projects/<name>`.

    {"repos": {"toys": {"url": "git@github.com:me/toys.git", "clone": "~/code/toys"}},
     "projects": {"game": {"repo": "toys", "folder": "game", "publish": ["site"], "read": {"hub": ["projects/kit"], "toys": ["kit"]}}}}

`guest: true` on a repository — we are guests there (a work one, someone else's): the project's card, `CLAUDE.md` and backlog are in the workshop,
`projects/<project>/`, and nothing is added to the repository; `dispatch merge` sends only its own branch, people merge it with a pull request. `branch` — the beginning
of that branch's name on the server (`feature/`, `wt/` by default), `agents` — which programs see its code (only claude by default).
`main` — the main branch's name, if not main. `clone` — the main copy on this machine (next to the workshop by default); `folder` — the project's folder in its repository ("." — the root, the default); `publish` — which places
the project's card may open (none by default); `read` — read-only neighbours: a repository or hub → paths.
The list is read from the workshop's origin/main, like the cards. Damaged — Broken: someone else's project must not be taken for our own.
The agent works in a copy of the workshop, the project's repository is inside it: `repos/<repository>/`.
Check the connection: `python3 tools/dispatch/repos.py` — a line per project, code 1 if something is wrong.
"""
from __future__ import annotations

import json
import os
import posixpath
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workshop  # noqa: E402

FILE = "repos.json"
MOUNT = "repos"  # the folder of the copy that holds other repositories; the workshop's git does not have it
MAIN = "refs/remotes/origin/main"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,62}")
BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*(?:[./][A-Za-z0-9_-]+)*")
GUEST_ONLY = ("branch", "agents")
FIELDS = {"repos": {"url": str, "clone": str, "main": str, "guest": bool, "branch": str, "agents": list}, "projects": {"repo": str, "folder": str, "publish": list, "read": dict}}


class Broken(ValueError):
    """repos.json is damaged, or the repository's copy is the wrong one."""


def clean(path, what: str = "path") -> str:
    """A path inside a repository: no "..", no full path and no pattern characters."""
    text = path.strip() if isinstance(path, str) else ""
    if not text or text.startswith(("/", "~")) or ".." in text.split("/") or re.search(r"[*?\[\]!\\\s,;&|$<>(){}'\"`#]", text):
        raise Broken(f"{what}: path {path!r} is not allowed")
    return posixpath.normpath(text)


def git(root, *args, timeout: float = 30) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, errors="replace", timeout=timeout)


@dataclass(frozen=True)
class Home:
    """Where a project lives: the repository, the folder in it, the main copy and what the workshop allowed it."""
    project: str
    repo: str
    url: str
    clone: Path
    folder: str = "."
    publish: tuple[str, ...] = ()
    read: dict = field(default_factory=dict)
    main: str = "main"
    guest: bool = False
    branch: str = "wt/"
    agents: tuple[str, ...] = ()

    @property
    def tip(self) -> str:
        """The repository's main branch as origin gave it."""
        return tip(self.main)

    def remote_branch(self, run_id: str) -> str:
        """The name of the run's branch on the server."""
        return f"{self.branch}{run_id}"

    @property
    def mount(self) -> str:
        """The repository in the run's copy."""
        return f"{MOUNT}/{self.repo}"

    @property
    def where(self) -> str:
        """The project's folder in the run's copy."""
        return self.inside(self.folder)

    @property
    def card(self) -> str:
        """The card: from the root of the project's repository, for a guest — from the workshop's root."""
        return f"{self.notes}/PROJECT.md" if self.guest else self.at("PROJECT.md")

    @property
    def notes(self) -> str:
        """The workshop's folder with the card, rules and backlog of a guest project."""
        return f"projects/{self.project}"

    def at(self, name: str) -> str:
        """A project's file — from the root of its repository."""
        return name if self.folder == "." else f"{self.folder}/{name}"

    def inside(self, path: str) -> str:
        """A path in the repository → a path in the run's copy."""
        path = clean(path)
        return self.mount if path == "." else f"{self.mount}/{path}"

    def record(self) -> dict:
        """What a run remembers: it shows that the list's line has not changed since."""
        more = {k: v for k, v, usual in (("main", self.main, "main"), ("guest", self.guest, False), ("branch", self.branch, "wt/")) if v != usual}
        return {"name": self.repo, "folder": self.folder, "url": self.url, "clone": str(self.clone), **more}


def parse(text: str, beside: Path) -> dict[str, Home]:
    """{project: Home}. An unknown field is an error: a typo in `publish` must not silently change the rules."""
    try:
        data = json.loads(text)
    except ValueError as e:
        raise Broken(f"{FILE}: {e}") from e
    if not isinstance(data, dict) or set(data) - set(FIELDS) or not all(isinstance(v, dict) for v in data.values()):
        raise Broken(f"{FILE}: an object with repos and projects is needed")
    for part, rows in data.items():
        for name, row in rows.items():
            at = f"{FILE}: {part}: {name}"
            if not NAME.fullmatch(name) or name == "hub" or ".." in name:
                raise Broken(f"{at} — name: Latin letters, digits, \".\", \"_\", \"-\"; hub is taken by the workshop")
            if not isinstance(row, dict) or set(row) - set(FIELDS[part]) or any(not isinstance(v, FIELDS[part][k]) or v == "" for k, v in row.items()):
                raise Broken(f"{at} — only {', '.join(FIELDS[part])}")
    repos, out = data.get("repos", {}), {}
    for name, row in repos.items():
        if "url" not in row:
            raise Broken(f"{FILE}: repos: {name} — url is needed")
        if not row.get("clone", "~").startswith(("~", "/")):
            raise Broken(f"{FILE}: repos: {name} — clone: a full path or a path from ~")
        if any(not BRANCH.fullmatch(row.get(k, "x").removesuffix("/")) for k in ("main", "branch")):
            raise Broken(f"{FILE}: repos: {name} — main and branch: a branch name and the beginning of one, Latin letters, digits, \".\", \"_\", \"-\", \"/\"")
        if not row.get("guest") and (extra := [k for k in GUEST_ONLY if k in row]):
            raise Broken(f"{FILE}: repos: {name} — {', '.join(extra)} only with guest: true")
        if not all(isinstance(a, str) for a in row.get("agents", [])):
            raise Broken(f"{FILE}: repos: {name} — agents: a list of programs")
    for name, row in data.get("projects", {}).items():
        at, repo = f"{FILE}: projects: {name}", row.get("repo")
        if repo not in repos:
            raise Broken(f"{at} — repository {repo!r} is not in repos")
        publish, read = row.get("publish", []), row.get("read", {})
        if not all(isinstance(p, str) for p in publish):
            raise Broken(f"{at} — publish: a list of places")
        if any(r != "hub" and r not in repos or not isinstance(paths, list) or not paths for r, paths in read.items()):
            raise Broken(f"{at} — read: a repository from repos or hub → a list of paths")
        out[name] = Home(project=name, repo=repo, url=repos[repo]["url"], clone=clone_of(repo, repos[repo], beside),
                         folder=clean(row.get("folder", "."), at), publish=tuple(publish),
                         read={r: [clean(p, at) for p in paths] for r, paths in read.items()}, main=repos[repo].get("main", "main"),
                         guest=repos[repo].get("guest", False), branch=repos[repo].get("branch", "wt/"),
                         agents=tuple(repos[repo].get("agents", ["claude"] if repos[repo].get("guest") else [])))
        if out[name].guest and not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", name):
            raise Broken(f"{at} — a guest's project name is the folder projects/{name}: lowercase Latin letters, digits, \".\", \"_\", \"-\"")
        for neighbour in read:
            if neighbour not in ("hub", repo):
                out[name].read[neighbour] = Neighbour(out[name].read[neighbour], repos[neighbour]["url"], clone_of(neighbour, repos[neighbour], beside),
                                                       repos[neighbour].get("main", "main"))
    return out


class Neighbour(list):
    """A neighbour's paths and where to take it from."""

    def __init__(self, paths, url: str, clone: Path, main: str = "main"):
        super().__init__(paths)
        self.url, self.clone, self.main = url, clone, main


def tip(main: str) -> str:
    return f"refs/remotes/origin/{main}"  # the full name: a tag or a branch would catch the short one


def clone_of(name: str, row: dict, beside: Path) -> Path:
    return Path(row["clone"]).expanduser() if "clone" in row else beside / name


def table(hub: Path | None = None) -> dict[str, Home]:
    """The list from the workshop's origin/main; no such branch (a new workshop) — from the copy's file."""
    hub = Path(hub or workshop.HUB)
    beside = workshop.main_copy(hub).parent
    if (hub / ".git").exists() and git(hub, "rev-parse", "--verify", "--quiet", f"{MAIN}^{{commit}}").returncode == 0:
        listed = git(hub, "ls-tree", "--name-only", "--full-tree", MAIN, "--", FILE)
        if listed.returncode != 0:
            raise Broken(f"{FILE}: git did not answer: {listed.stderr.strip()[:200]}")
        if not listed.stdout.strip():
            return {}
        shown = git(hub, "show", f"{MAIN}:{FILE}")
        if shown.returncode != 0:
            raise Broken(f"{FILE}: git did not answer: {shown.stderr.strip()[:200]}")
        return parse(shown.stdout, beside)
    own = hub / FILE
    return parse(own.read_text(encoding="utf-8"), beside) if own.is_file() else {}


def home(hub: Path, project: str) -> Home | None:
    """Where a project lives; None — in the workshop itself."""
    return None if project == "hub" else table(hub).get(project)


def of_run(run: dict, hub: Path) -> Home | None:
    """The run's repository. The run's record decides: someone else's run never becomes a run of the workshop.

    The line is gone or is about something else — Broken: there is nowhere to merge and publish until it is back."""
    if not run.get("repo"):
        return None
    now = home(hub, run.get("project") or "")
    if now is None or now.record() != run["repo"]:
        raise Broken(f"the run was started in repository {run['repo'].get('name')} ({run['repo'].get('url')}), but the line of project "
                     f"{run.get('project')} in {FILE} is now different or gone: put it back")
    return now


def folder(run: dict) -> str:
    """The working copy that has the run's commits: the project's repository or the workshop itself."""
    return run["repo_copy"] if run.get("repo") else run["worktree"]


def require_clone(clone: Path, url: str, name: str) -> None:
    """The folder is the main copy of exactly this repository: otherwise the push goes to the wrong place."""
    how = f"clone it: git clone {url} {clone}"
    if not (Path(clone) / ".git").is_dir():
        raise Broken(f"no repository {name} in {clone} — {how}")
    got = git(clone, "config", "--get-all", "remote.origin.url").stdout.split("\n")[:-1]
    push = git(clone, "config", "--get-all", "remote.origin.pushurl").stdout.strip()
    if got != [url] or push:
        raise Broken(f"{clone}: origin goes to {push or ', '.join(got) or 'nowhere'}, but {FILE} has {url} for {name}")


def show(home: Home, path: str) -> str | None:
    """A repository's file from its main branch on origin; none — None."""
    done = git(home.clone, "show", f"{home.tip}:{path}")
    return done.stdout if done.returncode == 0 else None


# ---------------------------------------------------------------- Claude Code trust


def trust_record() -> Path:
    folder = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(folder) / ".claude.json" if folder else Path.home() / ".claude.json"


def require_trust(clone: Path, name: str) -> None:
    """The owner opened this repository in Claude Code and answered that they trust it. The record is only read.

    The agent starts in the workshop's copy, and Claude Code shows no trust screen for a nested repository — so we ask here."""
    try:
        known = json.loads(trust_record().read_text(encoding="utf-8")).get("projects") or {}
    except (OSError, ValueError, AttributeError):
        known = {}
    rows = [known.get(p) for p in {str(clone), os.path.realpath(clone)}]
    if not any(isinstance(r, dict) and r.get("hasTrustDialogAccepted") is True for r in rows):
        raise Broken(f"repository {name} is not trusted yet in Claude Code. The owner does this once: "
                     f"`cd {clone} && claude`, answer \"Yes, I trust this folder\", leave (/exit) — and repeat the start")


def require_ready(home: Home) -> None:
    """Everything that goes into the run's copy is those very repositories, and the owner trusts them."""
    for name, url, clone in ((home.repo, home.url, home.clone),
                             *((n, r.url, r.clone) for n, r in home.read.items() if isinstance(r, Neighbour))):
        require_clone(clone, url, name)
        require_trust(clone, name)


def main() -> int:
    """Checking the connection: the line, copy and card of every project. No trust yet is a hint, not an error."""
    import dispatch_core
    import policy
    import repos  # the same module that policy sees
    bad, hub = 0, workshop.HUB
    try:
        found = repos.table(hub)
    except repos.Broken as e:
        print(f"error: {e}")
        return 1
    if not found:
        print(f"no connected repositories: {FILE} on the workshop's origin/main is empty or not pushed")
    for name, home in sorted(found.items()):
        try:
            repos.require_clone(home.clone, home.url, home.repo)
            card = policy.card_from_main(dispatch_core.Shell(), home.clone, name, home, hub)
        except (repos.Broken, policy.Refused) as e:
            bad += 1
            print(f"{name}: error: {e}")
            continue
        print(f"{name}: ok · {home.clone} · main branch {home.main} · check: {card.get('checks') or 'NONE'}")
        try:
            repos.require_ready(home)
        except repos.Broken as e:
            print(f"{name}: left to do: {e}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
