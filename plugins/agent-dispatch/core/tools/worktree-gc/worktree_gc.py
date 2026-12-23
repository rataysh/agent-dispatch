#!/usr/bin/env python3
"""worktree-gc: show (default) or remove (--apply) git worktrees nobody needs: in .claude/worktrees/ and light copies wt/<name>.

The rules are in rules.py (README.md lists them). Removal: ignored files found nowhere else are saved to
UML_STATE/kept/<copy>/, then `git worktree remove` without --force, then `git branch -d` (never -D) for a branch
merged into main. Terminals are not closed here: closed dispatcher runs are cleaned by `dispatch clean`.
"""
import argparse
import os
import subprocess
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import only_here  # noqa: E402
import rules  # noqa: E402
from rules import git, judge, list_worktrees, merged_into  # noqa: E402

SWEEP_BRANCH_PREFIXES = ('worktree-agent-', 'task/', 'feat/', 'claude/', 'wt/')


def size_kb(path):
    result = subprocess.run(['du', '-sk', str(path)], capture_output=True, text=True)
    try:
        return int(result.stdout.split()[0])
    except (IndexError, ValueError):
        return 0


def gb(kb):
    return f'{kb / 1024 / 1024:.1f} GB'


def delete_branch(repo, branch, log):
    """`git branch -d` only; git refuses unmerged branches and we keep them."""
    if not branch or not merged_into(repo, branch, 'main'):
        return
    result = git(repo, 'branch', '-d', branch, check=False)
    log.append(f'  branch {branch}: ' + ('deleted' if result.returncode == 0 else 'kept, ' + rules.repos.hide(result.stderr.strip())))


def merged_branches(repo, trees):
    """Local branches with our prefixes, merged into main, not checked out anywhere."""
    out = git(repo, 'branch', '--format=%(refname:short)', '--merged', 'main').stdout.split()
    checked_out = {tree.branch for tree in trees}
    return [name for name in out if name.startswith(SWEEP_BRANCH_PREFIXES) and name not in checked_out]


def verdict_line(tree):
    why = tree.why() or 'closed, everything is in main or on origin, nobody uses it'
    if tree.save and not tree.keep:
        why += f' · files to save: {len(tree.save)}'
    return (f"{'keep  ' if tree.keep else 'remove'} {tree.path.name:<42} {gb(tree.size_kb):>8}  "
            f"{tree.branch or 'detached'} · {why}")


def run(args, out=sys.stdout):
    main = list_worktrees(Path(args.repo or os.getcwd()))[0].path
    trees = list_worktrees(main)
    wanted = {Path(p).resolve() for p in args.path}
    if wanted:
        to_judge = [tree for tree in trees if tree.path.resolve() in wanted]
        if len(to_judge) != len(wanted):
            print('worktree-gc: no such worktree: ' + ', '.join(sorted(map(str, wanted))), file=sys.stderr)
            return 2
    else:
        to_judge = trees[1:]
    fresh, paths = rules.refresh(main), rules.open_paths()
    for tree in to_judge:
        judge(main, tree, Path(os.getcwd()), time.time(), fresh, paths)
        if tree.path.is_dir():
            tree.size_kb = size_kb(tree.path)
    removable = [tree for tree in to_judge if not tree.keep]
    free = sum(tree.size_kb for tree in removable)
    if args.summary:
        print(f'{len(to_judge)} worktree, {gb(sum(t.size_kb for t in to_judge))}, '
              f'can remove {len(removable)} ({gb(free)})', file=out)
        return 0
    branches = merged_branches(main, trees) if args.branches else []
    for tree in to_judge:
        print(verdict_line(tree), file=out)
    print(f'Total: remove {len(removable)} of {len(to_judge)}, free {gb(free)}', file=out)
    if args.branches:
        print(f'Local branches merged into main to delete (git branch -d): {len(branches)}', file=out)
    if not args.apply:
        print('Dry run: nothing is removed. To remove: --apply', file=out)
        return 0
    log, failed = [], 0
    for tree in removable:
        judge(main, tree, Path(os.getcwd()), time.time(), fresh, rules.open_paths())  # the list may be minutes old
        failed += not remove(main, tree, log)
    git(main, 'worktree', 'prune', check=False)
    for name in branches:
        delete_branch(main, name, log)
    print('\n'.join(log), file=out)
    return 1 if failed else 0


def keep_files(tree, log):
    """Save what is found only here; the folder, or None — not saved. A second call finds the same files and does nothing."""
    copy = rules.copy_of(tree.path)
    kept = rules.state_root() / 'kept' / (tree.path.name if copy == tree.path.resolve() else f'{copy.name}-{tree.path.name}')
    try:
        only_here.save(tree.path, tree.save, kept)
    except (OSError, only_here.Doubt) as error:
        log.append(f'not removed {tree.path.name}: {error}')
        return None
    return kept


def remove(main, tree, log):
    """Remove one just judged copy; True — removed. What is found only here is saved first."""
    if tree.keep:
        log.append(f'not removed {tree.path.name}: {tree.why()}')
        return False
    kept = keep_files(tree, log)
    if kept is None:
        return False
    if tree.locked:  # judged: the lock's pid is dead
        git(main, 'worktree', 'unlock', str(tree.path), check=False)
    result = git(main, 'worktree', 'remove', str(tree.path), check=False)
    if result.returncode != 0:
        log.append(f'not removed {tree.path.name}: {rules.repos.hide(result.stderr.strip())}')
        return False
    log.append(f'removed {tree.path.name}' + (f'; files found nowhere else ({len(tree.save)}): {kept}' if tree.save else ''))
    delete_branch(main, tree.branch, log)
    return True


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    parser.add_argument('--apply', action='store_true', help='remove; without the flag only a list')
    parser.add_argument('--path', action='append', default=[], help='only this worktree; may be repeated')
    parser.add_argument('--branches', action='store_true',
                        help='also delete local branches merged into main: task/ feat/ claude/ wt/ worktree-agent-')
    parser.add_argument('--summary', action='store_true', help='one line for lab-doctor')
    parser.add_argument('--repo', help='any checkout of the repository (default: the current folder)')
    return parser.parse_args(argv)


if __name__ == '__main__':
    sys.exit(run(parse(sys.argv[1:])))
