"""worktree-gc rules: which copy may be removed and why the others are kept (no side effects except `git fetch`).

One set of rules for .claude/worktrees/ and for light copies wt/<name> in UML_WORKTREES; `dispatch stop`, the
watcher and worktree_gc.py all ask here. Anything unknown is a reason to keep.
"""
from dataclasses import dataclass, field
from enum import Enum
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dispatch'))
from cards import FINISHED_RUN_STATES, parse_status, run_waits  # noqa: E402,F401  one list: tools/dispatch/run-states.json
import only_here  # noqa: E402
import repos  # noqa: E402
import workshop  # noqa: E402

IDLE_SECONDS = 24 * 3600
LOCK_PID = re.compile(r'\bpid (\d+)')
LIGHT_BRANCH_PREFIX = 'wt/'  # light copies made by tools/worktree/new
GIT_BUSY = ('rebase-merge', 'rebase-apply', 'MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'BISECT_LOG')


class Keep(Enum):
    MAIN = 'the main copy'
    OUTSIDE = 'not in .claude/worktrees/ and not a light copy wt/ of a run or in UML_WORKTREES'
    CALLER = 'the script was started from here'
    LOCKED = 'lock with a live pid (an agent is working)'
    LOCKED_NO_PID = 'lock without a pid'
    MISSING = 'no folder (git worktree prune removes it)'
    BROKEN = 'git did not answer about the copy'
    DIRTY = 'has uncommitted or untracked files'
    GIT_BUSY = 'unfinished rebase, merge or cherry-pick'
    NOT_PUSHED = 'has commits that are neither in main nor in a branch on origin'
    RUN_OPEN = 'the task is not closed'
    FRESH = 'no dispatcher run, and the copy was changed less than 24 h ago'
    IN_USE = 'a process works in the copy'
    NO_LSOF = 'cannot tell whether someone works in the copy'
    NESTED = "lies inside a run's copy: dispatch removes the whole of it"
    FILES = 'cannot sort out the ignored files'


@dataclass
class Worktree:
    path: Path
    head: str = ''
    branch: str = ''
    locked: bool = False
    lock_reason: str = ''
    prunable: bool = False
    keep: list = field(default_factory=list)
    detail: str = ''
    size_kb: int = 0
    save: list = field(default_factory=list)  # ignored files found nowhere else: saved before removal

    def why(self):
        return '; '.join(reason.value for reason in self.keep) + (f' [{self.detail}]' if self.detail else '')


def git(repo, *args, check=True, timeout=None):
    try:
        result = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True, errors='replace', timeout=timeout)
    except subprocess.TimeoutExpired as error:
        result = subprocess.CompletedProcess(error.cmd, 124, '', 'timeout')
    if check and result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {repos.hide(result.stderr.strip())}")
    return result


def list_worktrees(repo):
    """Parse `git worktree list --porcelain`; the first entry is the main checkout."""
    out = git(repo, 'worktree', 'list', '--porcelain').stdout
    trees = []
    for block in out.strip().split('\n\n'):
        tree = None
        for line in block.splitlines():
            key, _, value = line.partition(' ')
            if key == 'worktree':
                tree = Worktree(Path(value))
            elif key == 'HEAD':
                tree.head = value
            elif key == 'branch':
                tree.branch = value.removeprefix('refs/heads/')
            elif key == 'locked':
                tree.locked, tree.lock_reason = True, value
            elif key == 'prunable':
                tree.prunable = True
        if tree:
            trees.append(tree)
    return trees


def pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def branch_exists(repo, name):
    return git(repo, 'rev-parse', '--verify', '--quiet', f'refs/heads/{name}', check=False).returncode == 0


def merged_into(repo, commit, target):
    if not branch_exists(repo, target):
        return False
    return git(repo, 'merge-base', '--is-ancestor', commit, target, check=False).returncode == 0


def refresh(repo):
    """Fresh branches of origin; False — no connection, then only main is believed (a branch may be gone there)."""
    if 'origin' not in git(repo, 'remote', check=False).stdout.split():
        return False
    return git(repo, 'fetch', '--quiet', '--prune', 'origin', check=False, timeout=120).returncode == 0


def is_safe_elsewhere(repo, head, fresh):
    """Every commit of head is in main or, when origin has just answered, in a branch on origin (its main may be called otherwise)."""
    known = [*(['refs/heads/main'] if branch_exists(repo, 'main') else []), *(['--remotes=origin'] if fresh else [])]
    if not head or not known:
        return False
    result = git(repo, 'rev-list', '--max-count=1', head, '--not', *known, check=False)
    return result.returncode == 0 and not result.stdout.strip()


def idle_seconds(tree, now):
    """Seconds since the copy last changed: its top level, .git file, HEAD and commits.

    The index is left out on purpose: `git status` (this script included) may rewrite it.
    """
    admin = git_dir(tree)
    markers = [tree.path, tree.path / '.git', *([admin / 'HEAD', admin / 'logs' / 'HEAD'] if admin else [])]
    times = []
    for marker in markers:
        try:
            times.append(marker.stat().st_mtime)
        except OSError:
            pass
    return now - max(times) if times else 0


def git_dir(tree):
    out = git(tree.path, 'rev-parse', '--absolute-git-dir', check=False).stdout.strip()
    return Path(out) if out else None


def is_inside(path, folder):
    try:
        Path(path).resolve().relative_to(Path(folder).resolve())
        return True
    except ValueError:
        return False


def worktrees_roots():
    """Folders of light copies (tools/worktree/new): today's one (UML_WORKTREES overrides) and those of earlier runs."""
    return workshop.copies_dirs()


def state_root():
    return workshop.state_dir()


def copy_of(path):
    """The run's copy a folder belongs to: <copies>/<copy>/repos/<repo> → <copies>/<copy>; any other folder is its own copy."""
    path = Path(path).resolve()
    nested = path.parent.name == repos.MOUNT and path.parents[2] in [r.resolve() for r in worktrees_roots()]
    return path.parents[1] if nested else path


def is_light_copy(tree):
    nested = copy_of(tree.path) != tree.path.resolve()  # a neighbour to read has no branch
    return (nested and not tree.branch or tree.branch.startswith(LIGHT_BRANCH_PREFIX)) and any(is_inside(tree.path, r) for r in worktrees_roots())


def read_json(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def run_on(tree):
    """(is there a dispatcher run on this copy, why it is not closed yet); '' — closed."""
    state = state_root()
    cards = {card.stem: read_json(card, None) for card in sorted((state / 'runs').glob('*.json'))}
    runs = {name: run for name, run in cards.items() if isinstance(run, dict)}
    copy = copy_of(tree.path)
    if copy.name in cards and copy.name not in runs:
        return True, f'cannot read the record of run {copy.name}'
    asks = (read_json(state / 'asks.json', None) or {}).get('items') or []

    def status(name):
        try:
            return parse_status((state / 'status' / f'{name}.md').read_text())
        except OSError:
            return {}

    mine = [name for name, run in runs.items() if run.get('worktree')
            and Path(run['worktree']).expanduser().resolve() == copy]
    for name in mine:
        workers = [(r.get('run_id') or n, r, status(n)) for n, r in runs.items() if r.get('parent') == name]
        why = run_waits({**runs[name], 'run_id': name}, status(name), asks, workers)
        if why:
            return True, f'{name}: {why}'
    return bool(mine), ''


PROC = Path('/proc')


def names(folder):
    try:
        return list(folder.iterdir())
    except OSError:
        return []


def open_paths():
    """Working folders and open files of all processes: from /proc on Linux, from lsof elsewhere; None — not known."""
    if (PROC / 'self/fd').is_dir():
        found = set()
        for link in (x for pid in PROC.glob('[0-9]*') for x in (pid / 'cwd', pid / 'exe', *names(pid / 'fd'))):
            try:
                found.add(os.readlink(link))
            except OSError:  # the process has ended or belongs to someone else
                pass
        return [x for x in found if x.startswith('/')] or None
    try:
        out = subprocess.run(['lsof', '-n', '-P', '-w', '-Fn'], capture_output=True, text=True, errors='replace',
                             timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    return [line[1:] for line in out.splitlines() if line.startswith('n/')] or None


def in_use(tree, paths):
    roots = {str(tree.path), str(tree.path.resolve())}
    return any(str(p) == root or str(p).startswith(root + '/') for p in paths for root in roots)


def judge(main, tree, caller, now, fresh=False, paths=None, nested=False):
    """Fill tree.keep with every reason to keep it; empty — removable after tree.save is saved.

    fresh — refresh() has just succeeded; paths — open_paths() taken just now (None: not known);
    nested — the repositories inside this copy are judged by the caller: without it they are a reason to keep the copy.
    """
    keep = tree.keep = []
    tree.detail, tree.save = '', []
    if tree.path.resolve() == main.resolve():
        keep.append(Keep.MAIN)
        return
    if not (is_light_copy(tree) or is_inside(tree.path, main / '.claude' / 'worktrees')):
        keep.append(Keep.OUTSIDE)
        return
    inner = copy_of(tree.path) != tree.path.resolve()
    if inner and not nested:
        keep.append(Keep.NESTED)
    if is_inside(caller, tree.path):
        keep.append(Keep.CALLER)
    check_lock(main, tree)
    if tree.prunable or not tree.path.is_dir():
        keep.append(Keep.MISSING)
        return
    status = git(tree.path, 'status', '--porcelain', '-z', '-uall', '--ignored=matching', check=False)
    admin = git_dir(tree)
    if status.returncode != 0 or admin is None:
        keep.append(Keep.BROKEN)
        return
    rows = [row for row in status.stdout.split('\0') if row]
    ignored = [row[3:] for row in rows if row.startswith('!! ')]
    if len(ignored) != len(rows):
        keep.append(Keep.DIRTY)
    if any((admin / name).exists() for name in GIT_BUSY):
        keep.append(Keep.GIT_BUSY)
    if not is_safe_elsewhere(main, tree.head, fresh):
        keep.append(Keep.NOT_PUSHED)
    has_run, why = run_on(tree)
    if why:
        keep.append(Keep.RUN_OPEN)
        tree.detail = why
    elif not has_run and idle_seconds(tree, now) < IDLE_SECONDS:
        keep.append(Keep.FRESH)
    if paths is None:
        keep.append(Keep.NO_LSOF)
    elif in_use(tree, paths):
        keep.append(Keep.IN_USE)
    try:
        tree.save = only_here.find(tree.path, main, without_nested(tree.path, ignored) if nested else ignored, workshop.HUB if inner else main)
    except (OSError, only_here.Doubt) as error:
        keep.append(Keep.FILES)
        tree.detail = '; '.join(filter(None, [tree.detail, str(error)]))


def without_nested(copy, ignored):
    """The same entries, where repos/ is replaced by what lies in it besides worktrees."""
    folder = copy / repos.MOUNT
    inside = [f'{repos.MOUNT}/{p.name}' for p in sorted(folder.iterdir()) if not (p / '.git').is_file()] if folder.is_dir() else []
    return [e for e in ignored if e.rstrip('/') != repos.MOUNT] + (inside if f'{repos.MOUNT}/' in ignored else [])


def check_lock(main, tree):
    if tree.locked:
        # porcelain drops a multi-word reason on some git versions; read the lock file itself
        try:
            reason = ((git_dir(tree) or main / '.git' / 'worktrees' / tree.path.name) / 'locked').read_text(errors='replace')
        except OSError:
            reason = tree.lock_reason
        match = LOCK_PID.search(reason)
        if not match:
            tree.keep.append(Keep.LOCKED_NO_PID)
        elif pid_alive(int(match.group(1))):
            tree.keep.append(Keep.LOCKED)
