"""What `dispatch start` checks before the start: the scope is not wider than allowed, workers of one lead do not overlap."""
from __future__ import annotations

import re

from cards import always_writable, default_scope, in_scope, is_new
from policy import Refused


def require_scope(scope: list[str], project: str, card: dict, parent: dict | None, outside: str | None, home=None) -> None:
    """scope ⊆ the project's scope from its card; for a run started by an agent — also ⊆ that agent's own scope."""
    if outside:
        return
    limits = [] if (parent or {}).get("scope_outside") else [(f"the scope of project {project}", default_scope(project, card, home))]
    if parent:
        limits.append((f"the scope of run {parent['run_id']}", parent["scope_paths"]))
    for name, allowed in limits:
        wide = [p for p in scope if not in_scope(p, allowed, always_writable(home)) and not is_new(p, (parent or {}).get("new_in"))]
        if wide:
            raise Refused(f"--scope is wider than {name} ({', '.join(allowed)}): {', '.join(wide)}. If the task needs it — a run for the "
                          "other project (shared things — hub), or the dispatcher starts it with --outside \"<why>\"")


def require_same_repo(role: str, parent: dict | None, home=None) -> None:
    """An agent of a project from another repository starts writing helpers only there: otherwise they would work without its limits."""
    own = (parent or {}).get("repo")
    if own and role != "research" and (home is None or home.record() != own):
        raise Refused(f"run {parent['run_id']} works in repository {own.get('name')} — its helpers work only there too")


def overlap(a: list[str], b: list[str]) -> list[str]:
    """Common paths of two scopes, nested folders included; the shared problem journal does not count. Case is ignored: a macOS disk."""
    out = []
    for x in a:
        for y in b:
            p, q = x.casefold(), y.casefold()
            if any(re.fullmatch(r"(repos/[^/]+/)?work/problems(/.*)?", z) for z in (p, q)):
                continue
            if p == q or "." in (p, q) or p.startswith(q + "/") or q.startswith(p + "/"):
                out.append(x if len(x) >= len(y) else y)
    return list(dict.fromkeys(out))


def require_worker(scope: str | None, done: str | None) -> None:
    missing = [f for f, v in (("--scope", scope), ("--done", done)) if not (v or "").strip()]
    if missing:
        raise Refused(f"a worker needs {' and '.join(missing)}: its own write scope and a criterion of done")


def require_free(scope: list[str], live: list[dict]) -> None:
    """live — live workers of the same lead."""
    for run in live:
        common = overlap(scope, run.get("scope_paths") or ["."])
        if common:
            raise Refused(f"the scope overlaps with live worker {run['run_id']} \"{run.get('title')}\": {', '.join(common)}. "
                          f"Split the scopes, wait for it or finish it: `dispatch stop {run['run_id']}`")
