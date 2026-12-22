# worktree

A sparse copy of the hub for one project — a git worktree with sparse-checkout (megabytes instead of hundreds). `tools/dispatch/dispatch start` uses it; cleanup — [worktree-gc](../worktree-gc/README.md).

```bash
tools/worktree/new --project demo-b --name demo-b-shop          # → {"path": ".../demo-b-shop", "branch": "wt/demo-b-shop"}
tools/worktree/new --project hub --name hub-hooks --base main
```

- Folder — `$UML_WORKTREES/<name>` (by default `<copies>/<name>`), branch — `wt/<name>` from `--base` (by default `main`). Orca finds the copy by path, no registration needed.
- The base always has fresh `origin/main`: a lagging one gets it by a merge in the new branch (the base itself does not change), a conflict or no connection to origin — refusal.
- In the copy: root files, `.claude/`, `.agents/` (Antigravity hooks), `tools/`, `work/`, `docs/`, top-level files of `projects/` (`README.md` — project profiles) and `projects/<project>/`, files of `stacks/` and the project's stack `stacks/<kind>/` (the card's `kind`); plus `sparse_extra` and `sparse_read` from the YAML header of `projects/<project>/PROJECT.md` — paths from the repository root (folder or file); a run may write in `sparse_extra`, `sparse_read` it only reads. `hub` — without project folders, with all stacks, its card is `PROJECT.md` in the root.
- A project from another repository (`repos.json`, [rules](../dispatch/README.md)): a workshop copy without projects, inside `repos/<repository>/` — its repository on branch `wt/<name>` and neighbours without a branch ([nested.py](nested.py)); the JSON also has `repo`. A root project gets the whole repository, a folder one — root files, common folders, itself and `sparse_*`.
- A technology with generated folders describes them in `stacks/<stack>/stack.json` ([format](../stack/README.md)): for a project with its marker folder they don't get into the copy, and the root of the copy has its mark (in the common `info/exclude`, it does not make the copy dirty).
- A refusal with a clear reason and code 1: a name not `a-z 0-9 . _ -`, the folder or branch `wt/<name>` already exists, no project or base, a `sparse_extra` path goes outside the repository. On a failure halfway the copy and branch are removed.

Tests (a temporary repository): `python3 -m unittest discover -s tools/worktree`.
