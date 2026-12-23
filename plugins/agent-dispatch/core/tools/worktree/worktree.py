#!/usr/bin/env python3
"""worktree new: a light (sparse) git worktree of the hub for one project; prints JSON {path, branch}.

Copy = root files, .claude/, tools/, work/, docs/, the top-level files of projects/ and projects/<project>/,
its stack stacks/<kind>/ (`kind` of PROJECT.md; hub: all stacks), plus `sparse_extra` (the run may write there)
and `sparse_read` (only to read) from projects/<project>/PROJECT.md (front matter, repo-root paths). Project `hub`: no project folder,
its card is PROJECT.md in the root.
A technology with generated folders names them in stacks/<stack>/stack.json (tools/stack/traits.py): they never come in,
and its reminder is written to the root of the copy.
A project of another repository (repos.json, tools/dispatch/repos.py): nested.py puts that repository into the copy of the hub.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path[:0] = [str(Path(__file__).resolve().parent), *(str(Path(__file__).resolve().parents[1] / name) for name in ('dispatch', 'stack'))]
from fresh import Stale, fresh_base  # noqa: E402
from cards import as_list, parse_card  # noqa: E402  one PROJECT.md parser for dispatch and worktree
import nested  # noqa: E402
import repos  # noqa: E402
import traits  # noqa: E402
import workshop  # noqa: E402

BRANCH_PREFIX = 'wt/'
NAME = re.compile(r'^[a-z0-9][a-z0-9._-]{0,62}$')
BASE_DIRS = ('.claude', '.agents', 'tools', 'work', 'docs')


class Refused(Exception):
    """A clear reason not to create the copy (bad name, taken, unknown project)."""


def git(repo, *args, check=True):
    result = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True)
    if check and result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {repos.hide(result.stderr.strip())}")
    return result


def worktrees_root():
    return workshop.copies_dir()


def exists_at(repo, ref, path):
    return git(repo, 'cat-file', '-e', f'{ref}:{path}', check=False).returncode == 0


def sparse_extra(text):
    """`sparse_extra` from the YAML front matter of PROJECT.md (one parser: tools/dispatch/cards.py); absent → []."""
    return as_list(parse_card(text).get('sparse_extra'))


def sparse_read(text):
    """`sparse_read`: in the copy like `sparse_extra`, but outside the write scope of the run (cards.default_scope)."""
    return as_list(parse_card(text).get('sparse_read'))


def clean_extra(path):
    """Repo-root relative folder or file; refuses absolute paths and `..`."""
    path = path.strip().strip('/')
    if not path or '..' in path.split('/') or path.startswith('~'):
        raise Refused(f'sparse_extra / sparse_read: wrong path {path!r}')
    return path


def stack_of(repo, base, project):
    """stack.json whose marker folder the project has, or None."""
    for path in git(repo, 'ls-tree', '-r', '--name-only', base, 'stacks/').stdout.splitlines():
        if path.count('/') == 2 and path.endswith('/' + traits.NAME):
            stack = traits.parse(path, git(repo, 'show', f'{base}:{path}').stdout)
            if exists_at(repo, base, f"projects/{project}/{stack['marker']}"):
                return stack
    return None


def patterns(project, extra, generated=(), kind=None):
    """No-cone sparse patterns: root files, base folders, projects/ top-level files, the project, its stack, extras."""
    lines = ['/*', '!/*/'] + [f'/{d}/' for d in BASE_DIRS] + ['/projects/*', '!/projects/*/']
    if project == 'hub':
        lines.append('/stacks/')
    else:
        lines += ['/stacks/*', '!/stacks/*/'] + ([f'/stacks/{kind}/'] if kind else [])
        lines.append(f'/projects/{project}/')
        lines += [f'!/projects/{project}/{d}/' for d in generated]
    lines += [f'/{p}' for p in extra]  # no trailing slash: matches a file or a whole folder
    return lines


def add_exclude(repo, entry):
    """Ignore `entry` in every worktree via the shared info/exclude (idempotent)."""
    common = Path(git(repo, 'rev-parse', '--path-format=absolute', '--git-common-dir').stdout.strip())
    exclude = common / 'info' / 'exclude'
    exclude.parent.mkdir(parents=True, exist_ok=True)
    text = exclude.read_text() if exclude.exists() else ''
    if entry not in text.splitlines():
        exclude.write_text(text + ('' if text.endswith('\n') or not text else '\n') + entry + '\n')


def new(repo, project, name, base='main', root=None, expect=None, agent='claude'):
    """Create the light copy; returns {'path', 'branch'} (and 'repo' — the nested repository). Raises Refused with a clear reason."""
    home = repos.home(repo, project)
    if expect and (home.repo if home else 'hub') != expect:
        raise Refused(f'project {project} is no longer there ({expect}): the line of {repos.FILE} changed, repeat')
    if home:
        return nested.new(sys.modules[__name__], repo, home, name, base, Path(root) if root else worktrees_root(), agent)
    if not NAME.match(name):
        raise Refused(f'name {name!r}: only a-z 0-9 . _ -, starts with a letter or a digit, up to 63 characters')
    if project != 'hub' and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', project):
        raise Refused(f'project {project!r}: wrong name')
    if git(repo, 'rev-parse', '--verify', '--quiet', f'{base}^{{commit}}', check=False).returncode != 0:
        raise Refused(f'base {base!r} is not found')
    root = Path(root) if root else worktrees_root()
    path = root / name
    branch = BRANCH_PREFIX + name
    if path.exists():
        raise Refused(f'name {name!r} is taken: folder {path} already exists')
    if git(repo, 'rev-parse', '--verify', '--quiet', f'refs/heads/{branch}', check=False).returncode == 0:
        raise Refused(f'name {name!r} is taken: branch {branch} already exists')
    def run(*args):
        result = git(repo, *args, check=False)
        return result.returncode, result.stdout, result.stderr

    try:
        base = fresh_base(run, base)  # card and stack below are read from the fresh commit
    except Stale as error:
        raise Refused(str(error))
    extra, stack, kind = [], None, None
    if project != 'hub' and not exists_at(repo, base, f'projects/{project}'):
        raise Refused(f'no project projects/{project} in {base}')
    card = git(repo, 'show', f"{base}:{'' if project == 'hub' else f'projects/{project}/'}PROJECT.md", check=False)
    if card.returncode == 0:
        extra = [clean_extra(p) for p in sparse_extra(card.stdout) + sparse_read(card.stdout)]
        kind = parse_card(card.stdout).get('kind')
        kind = kind if isinstance(kind, str) and NAME.match(kind) else None
    if project != 'hub':
        try:
            stack = stack_of(repo, base, project)
        except traits.Damaged as error:
            raise Refused(str(error))
    workshop.private(root)
    git(repo, 'worktree', 'add', '--no-checkout', str(path), '-b', branch, base)
    try:
        git(path, 'sparse-checkout', 'set', '--no-cone', *patterns(project, extra, stack['generated'] if stack else (), kind))
        git(path, 'read-tree', '-mu', 'HEAD')
        if stack and 'note' in stack:
            note = stack['note']
            add_exclude(repo, '/' + note['file'])
            (path / note['file']).write_text(note['text'] + '\n')
    except Exception:
        git(repo, 'worktree', 'remove', '--force', str(path), check=False)
        git(repo, 'branch', '-D', branch, check=False)  # just created here, has no own commits
        raise
    return {'path': str(path), 'branch': branch}


def main(argv=None):
    parser = argparse.ArgumentParser(prog='tools/worktree/new', description=__doc__.split('\n', 1)[0])
    parser.add_argument('--project', required=True, help='folder in projects/ or hub')
    parser.add_argument('--name', required=True, help='name of the copy: folder in UML_WORKTREES and branch wt/<name>')
    parser.add_argument('--base', default='main', help='start from this branch (default: main)')
    parser.add_argument('--repo', default=os.getcwd(), help='any checkout of the hub (default: the current folder)')
    parser.add_argument('--expect', help='repository where the project lives by repos.json (hub — here); another one — refused')
    parser.add_argument('--agent', default='claude', help='whose record of trusted folders to ask: claude or codex')
    args = parser.parse_args(argv)
    try:
        print(json.dumps(new(Path(args.repo), args.project, args.name, args.base, expect=args.expect, agent=args.agent), ensure_ascii=False))
    except (Refused, repos.Broken, workshop.Broken) as error:
        print(f'worktree new: {error}', file=sys.stderr)
        return 1
    except RuntimeError as error:
        print(f'worktree new: git error: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
