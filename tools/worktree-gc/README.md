# worktree-gc

Cleanup of repository copies (git worktree) that nobody needs: chat copies in `.claude/worktrees/` and sparse `wt/<name>` in `UML_WORKTREES` ([worktree](../worktree/README.md)). Python + git, from any checkout. Copies of closed tasks together with their terminal are removed by [dispatch](../dispatch/README.md) by these same rules: on `dispatch stop` and by itself, from the watcher.

```bash
python3 tools/worktree-gc/worktree_gc.py                    # list only: remove / keep · size · reason
python3 tools/worktree-gc/worktree_gc.py --apply            # remove everything that passed the checks
python3 tools/worktree-gc/worktree_gc.py --path <wt> --apply   # only the named copy, several allowed
python3 tools/worktree-gc/worktree_gc.py --apply --branches # also local branches merged into main
python3 tools/worktree-gc/worktree_gc.py --summary          # one line for lab-doctor
```

The rules are the same for all copies ([rules.py](rules.py)). A copy is removed only if **everything** holds; in doubt it stays and the reason is printed:

1. not the main copy, not the one the script is run from, and it lies in one of the two places above or where runs kept their copies before (outside `.claude/worktrees/` — only `wt/*` branches);
2. no uncommitted and untracked files, no unfinished rebase or merge; git responds;
3. every commit is in `main` or in a branch on origin (before the check — `git fetch --prune`; no connection — only `main` counts);
4. the task on this copy is closed: `run_waits` in [cards.py](../dispatch/cards.py). A merged one — only with `state: done` in the status; a question to the owner or a working worker — not closed. No dispatcher run — the copy was not changed for 24 hours;
5. no process has its working folder or an open file inside (`/proc` on Linux, otherwise `lsof`; no answer — keep), no lock with a live pid or without a pid;
6. ignored files are sorted out ([only_here.py](only_here.py)). What one command makes again (`node_modules`, `__pycache__`, `dev-build`, `.wrangler`, the cache from `stacks/<stack>/stack.json`) goes with the copy. What exists in the main copy at the same path with the same content — too. The rest (recordings, videos, databases, snapshots) is first copied to `$UML_STATE/kept/<copy>/` and compared byte by byte; failed — the copy stays. A file with keys (`.env`, `*.pem`…) is copied nowhere: the copy waits for a person. `Recordings/check/` at the root of a copy goes with it too: an agent puts there the shots and builds it made only to check its work. A file of keys there still keeps the copy.

If a copy contains other repositories (`repos/<repository>/`), this script leaves the whole copy alone; `dispatch` checks each against its `main` and removes all together or none.

Right before removal every copy is checked once more. Removal: `git worktree remove` without `--force` (the lock of a dead pid is lifted first), `git worktree prune`, `git branch -d` (never `-D`) for a branch merged into `main`. `--branches`: also local `task/ feat/ claude/ wt/ worktree-agent-*`, merged into `main` and checked out nowhere. Branches on origin are not touched.

Exit code: 0 — success, 1 — at least one copy from the list was not removed, 2 — `--path` not found.

Tests (a temporary repository with origin and real worktrees, a test for every refusal): `python3 -m unittest discover -s tools/worktree-gc`.
