"""How far a run may write, before the start and after it. The task often needs a folder the project's card does not open: a game that goes to the site needs the folder of the site,
"a new game" needs a folder that is not there yet. Found out in the middle of the work, it cost a question, an hour and a restart.

Only for the dispatcher's own starts: an agent gives its helpers no more than it has. Nothing here is a consent to merge or publish.
"""
from __future__ import annotations

import re

import dispatch_core as core
import launch
import policy
import repos
import targets
from cards import in_scope, is_new

URL = re.compile(r"https?://\S+")
PATH = re.compile(r"(?<![\w./~$}-])(?:repos/[\w.-]+(?:/[\w.-]+)*|projects/[\w.-]+)")
ALL = "all"


class Around:
    """The projects beside this one: {name: folder from the root of the copy}, and the folder new ones are made in."""

    def __init__(self, hub, project: str, home):
        self.home, self.project = home, project
        if home:
            self.projects = {h.project: h.where for h in repos.table(hub).values() if h.repo == home.repo and h.folder != "."}
            base = home.folder.rpartition("/")[0]
            self.base = home.inside(base) if base else ""
        else:
            self.projects = {p.name: f"projects/{p.name}" for p in (hub / "projects").iterdir() if p.is_dir()} if (hub / "projects").is_dir() else {}
            self.base = "projects"
        self.hub = hub

    def path(self, name: str) -> str:
        """A project's name or a path → the path from the root of the copy."""
        return self.projects.get(name, name)

    def short(self, path: str) -> str:
        return next((n for n, p in self.projects.items() if p == path), path)

    def known(self) -> list[str]:
        """What the folder of projects holds in the main branch now: those are not new."""
        root, tip, where = (self.home.clone, self.home.tip, self.base.removeprefix(self.home.mount + "/")) if self.home else (self.hub, repos.MAIN, self.base)
        done = repos.git(root, "ls-tree", "--name-only", tip, f"{where}/")
        names = {line.rpartition("/")[2] for line in done.stdout.splitlines()} if done.returncode == 0 else set()
        if not names and (root / where).is_dir():
            names = {p.name for p in (root / where).iterdir()}
        return sorted(names | {p.rpartition("/")[2] for p in self.projects.values()})


def named(task: str, around: Around) -> list[str]:
    """The folders beside its own the task speaks of. A project whose name is also an ordinary word counts only in `quotes` or beside the word "project"."""
    text = URL.sub(" ", task)
    out = []
    for m in PATH.finditer(text):
        path = m.group().rstrip(".")
        if path.startswith("projects/") and around.home:
            path = around.home.inside(path) if around.base.endswith("/projects") else path
        if f"{around.base}/".startswith(path + "/"):  # the folder of all projects or the whole repository: no project is named
            continue
        known = next((p for p in around.projects.values() if path == p or path.startswith(p + "/")), None)
        out.append(known or path)
    for name, path in around.projects.items():
        n = re.escape(name)
        plain = rf"(?<![\w/.-]){n}(?![\w/-]|\.\w)" if "-" in name else rf"`{n}`|(?<!\w)projects?\s+[\"'«“]?{n}(?![\w/-])|(?<![\w/.-]){n}\s+project(?!\w)"
        if re.search(plain, text):
            out.append(path)
    return list(dict.fromkeys(out))


def of_places(task: str, around: Around) -> list[str]:
    """The folders of the places the task publishes to: `folder` in the command of the place's description. "Ready for the site" needs them as well as "publish"."""
    book = targets.current()
    said = {book.name_of(m) for m in book.finditer(URL.sub(" ", task))}
    if not said and not book.speech.publish.search(task):
        return []
    folders = {c["folder"].rstrip("/").rpartition("/")[2]: None for name, place in book.places.items() if not said or name in said for c in place.get("commands", []) if c.get("folder")}
    return [around.projects[f] for f in folders if f in around.projects]


def settle(paths, project: str, home, task: str, by_hand: bool, scope: list[str], add=(), only_read=(), new_project: bool = False) -> dict:
    """{scope_paths, new_in, read, why} for a run the dispatcher starts; what the task names and nobody has decided about — Refused, before anything is made."""
    around = Around(core.workshop.main_copy(paths.hub) if not home else paths.hub, project, home)
    given = core.check_scope(paths, ",".join(around.path(a) for a in add), home) if add else []
    if home and home.mount in given:
        raise policy.Refused(f"--add {home.mount}: the whole repository is too much, name the folders")
    out, why = [*scope, *(p for p in given if not in_scope(p, scope, ()))], ["added by the dispatcher"] if given else []
    if "." in scope:
        return {"scope_paths": scope, "new_in": None, "read": [], "why": ""}
    reads = [around.path(r) for r in only_read]
    places, names = of_places(task, around), named(task, around)
    if places and around.projects.get(project) in places:  # the site itself publishes: the games it is told of are part of the work
        places += [p for p in names if p in around.projects.values()]
    if places and not by_hand:
        more = [p for p in dict.fromkeys(places) if not in_scope(p, out, ()) and p not in reads]
        out += more
        why += ["the task is about publishing"] if more else []
    makes = bool(core.speech.local().new_project.search(task)) and bool(around.base)
    if new_project and not around.base:
        raise policy.Refused("--new-project: this project is a whole repository, there is no folder of projects beside it")
    fresh = {"in": around.base, "known": around.known()} if new_project or makes and not by_hand else None
    why += ["the task makes a new project"] if fresh else []
    if ALL not in only_read:
        left = [p for p in dict.fromkeys([*names, *places]) if not in_scope(p, [*out, *reads], ("work/problems",)) and not (home and p == home.mount)]
        away = [p for p in left if home and not in_scope(p, [home.mount], ()) or not home and p.startswith("repos/")]
        away = [p for p in away if not (home and any(p == f"repos/{r}" or p.startswith(f"repos/{r}/") for r in home.read))]  # its card already lets it read there
        left = [p for p in left if in_scope(p, [home.mount], ()) or not p.startswith("repos/")] if home else [p for p in left if p not in away]
        left = [p for p in left if p not in away]
        lost = ["makes a new project: `--new-project`"] if makes and not fresh else []
        if left:
            short = [around.short(p) for p in left]
            lost.append(f"names {', '.join(short)}, closed to this run: to write there {' '.join(f'--add {s}' for s in short)}; only to look {' '.join(f'--only-read {s}' for s in short)}")
        if away:
            lost.append(f"names another repository, {', '.join(away)}: writing there is a run of its own; only to look — {' '.join(f'--only-read {a}' for a in away)}")
        if lost:
            raise policy.Refused(f"the scope before the start ({', '.join(around.short(p) for p in out)}). The task {'; it '.join(lost)}. Everything named is only spoken of — `--only-read all`")
    look = [p for p in reads if p in around.projects.values() or home and p.startswith(home.mount + "/")]
    return {"scope_paths": out, "new_in": fresh, "read": look, "why": "; ".join(why)}


def words(scope: list[str], fresh: dict | None) -> str:
    """For the brief."""
    return ", ".join(f"`{p}`" for p in scope) + (f" and new folders in `{fresh['in']}/`: a project that is not there yet, not one of the others" if fresh else "") + "; and the journal of problems"


def unfold(sh, run: dict, folders: list[str], fresh: dict | None = None) -> None:
    """The run's copy is light: the folders it may now write or read appear in it."""
    copy = repos.folder(run)
    if sh.git(copy, "sparse-checkout", "list")[0] != 0:
        return  # a full copy has everything
    mount = f"{repos.MOUNT}/{run['repo']['name']}/" if run.get("repo") else ""
    lines = []
    if fresh:
        base = fresh["in"].removeprefix(mount)
        lines = [f"/{base}/*/", *(f"!/{base}/{n}/" for n in fresh["known"] if not (core.Path(copy) / base / n).exists())]
    lines += [f"/{f.removeprefix(mount)}" for f in folders]
    code, _, err = sh.git(copy, "sparse-checkout", "add", *lines) if lines else (0, "", "")
    if code != 0:
        raise core.DispatchError(f"the folders did not appear in the copy: {core.clip(err, 300)}")


def widen(sh, paths, run_id: str, add: list[str], why: str) -> str:
    """`dispatch scope <run> --add <path> "<why>"`: a running agent may write there too. Its guard reads the run's record, so no restart is needed."""
    core.require_on(paths)
    run = core.load_run(paths, run_id)
    if not why.strip() or not add:
        raise core.DispatchError("scope: --add <path or project> and the reason are needed")
    if run.get("machine"):
        return core.far(paths, run, "scope", add=add, why=why)
    if run.get("role") == "research" or run.get("plain"):
        raise core.DispatchError(f"{run_id}: " + ("a researcher writes only its report" if run.get("role") == "research" else "it works in an ordinary folder, the whole of it is open"))
    if run.get("rejected") or not core.run_open(run, core.read_status(paths, run_id)):
        raise core.DispatchError(f"{run_id} is finished: a new task is a new start")
    home = repos.of_run(run, paths.hub)
    around = Around(core.workshop.main_copy(paths.hub) if not home else paths.hub, run["project"], home)
    want = core.check_scope(paths, ",".join(around.path(a) for a in add), home)
    if "." in want or home and home.mount in want:
        raise core.DispatchError("scope: the whole repository is too much, name the folders")
    with core.edit_run(paths, run_id) as run:
        new = [p for p in want if not in_scope(p, run["scope_paths"], ())]
        if not new:
            raise core.DispatchError(f"{run_id} may write there already: {', '.join(run['scope_paths'])}")
        if run.get("role") == "worker":
            try:
                launch.require_free(new, [r for r in core.live_workers(paths, run.get("parent"), run["project"]) if r["run_id"] != run_id])
            except policy.Refused as e:
                raise core.DispatchError(str(e))
        unfold(sh, run, new)
        run["scope_paths"] = [*run["scope_paths"], *new]
        run["scope_outside"] = "; ".join(x for x in (run.get("scope_outside"), why.strip()) if x)
    said = f"{run_id} may now write also in {', '.join(new)}"
    try:
        core.cmd_send(sh, paths, run_id, f"The dispatcher has widened your write scope: also {', '.join(new)} — {why.strip()}. The guard and the merge know it; the folder is in your copy. Go on.")
    except core.DispatchError as e:
        return f"{said}; the message did not reach it ({e}) — it learns of it by trying"
    return said


__all__ = ["is_new", "settle", "unfold", "widen", "words"]
