"""Copy for a project of another repository (repos.json): a light copy of the hub with that repository inside.

    <copy>/                    light worktree of the hub, branch wt/<name>: rules, hooks, tools; the agent starts here
    <copy>/repos/<repo>/       worktree of the project's repository, branch wt/<name>: the only place to commit
    <copy>/repos/<neighbour>/  worktree of a repository to read, no branch

In a workshop the agent starts in the hub's part: Claude Code loads the hub's settings, and a .claude/settings.json of the nested
repository is not the settings of the session. Installed as a plugin, the agent starts in the nested repository (dispatch_core.new_run):
its settings and hooks work too, only switching all hooks off is overridden.
"""
import os
from pathlib import Path

from fresh import Stale, fresh_base
import repos
import workshop

EXCLUDE = f'/{repos.MOUNT}/'


def git(repo, *args):
    done = repos.git(repo, *args, timeout=300)
    return done.returncode, done.stdout, done.stderr


def must(repo, *args):
    code, out, err = git(repo, *args)
    if code != 0:
        raise RuntimeError(f"git {' '.join(args)}: {err.strip()}")
    return out


def base_of(wt, repo, base, trunk='main'):
    if base == 'main' and git(repo, 'rev-parse', '--verify', '--quiet', repos.tip(trunk) + '^{commit}')[0] == 0:
        base = repos.tip(trunk)  # the usual start: a local main may be old, or absent when the repository calls it otherwise
    if git(repo, 'rev-parse', '--verify', '--quiet', f'{base}^{{commit}}')[0] != 0:
        raise wt.Refused(f'base {base!r} is not found in {repo}')
    try:
        return must(repo, 'rev-parse', fresh_base(lambda *args: git(repo, *args), base, trunk) + '^{commit}').strip()
    except Stale as error:
        raise wt.Refused(str(error))


def folders(wt, home, extra):
    """Sparse patterns of the project's repository; a project in its root gets the whole of it."""
    if home.folder == '.':
        return None
    return ['/*', '!/*/', *(f'/{d}/' for d in wt.BASE_DIRS), f'/{home.folder}/', *(f'/{p}' for p in extra)]


def hub_part(wt, home, kind):
    return ['/*', '!/*/', *(f'/{d}/' for d in wt.BASE_DIRS), '/projects/*', '!/projects/*/', '/stacks/*', '!/stacks/*/',
            *([f'/stacks/{kind}/'] if kind else []), *([f'/{home.notes}/'] if home.guest else []), *(f'/{p}' for p in home.read.get('hub', []))]


def add(made, repo, path, commit, patterns, branch=None):
    """made — what we have created: written right after creation, so the rollback does not touch a foreign copy of the same name."""
    must(repo, 'worktree', 'add', '--no-checkout', *(['--no-track', '-b', branch] if branch else ['--detach']), str(path), commit)
    made.append((repo, path, branch))
    if patterns is not None:
        must(path, 'sparse-checkout', 'set', '--no-cone', *patterns)
    must(path, 'read-tree', '-mu', 'HEAD')


def link_skills(wt, hub, home, path):
    """The project's skills → links in the root of the copy, where the session starts and looks for them. The workshop's skill of the same
    name stays; a guest's repository gives none: what is written there is not ours."""
    if home.guest:
        return
    for skill in sorted((path / home.where / '.claude' / 'skills').glob('*/SKILL.md')):
        link = path / '.claude' / 'skills' / skill.parent.name
        if wt.NAME.match(link.name) and not link.exists():
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(os.path.relpath(skill.parent, link.parent))
            wt.add_exclude(hub, f'/.claude/skills/{link.name}')


def new(wt, hub, home, name, base, root, agent='claude'):
    """wt — module worktree (its rules for names and folders). Returns {'path', 'branch', 'repo'}."""
    if not wt.NAME.match(name):
        raise wt.Refused(f'name {name!r}: only a-z 0-9 . _ -, starts with a letter or a digit, up to 63 characters')
    repos.require_ready(home, agent)
    path, branch = root / name, wt.BRANCH_PREFIX + name
    if path.exists():
        raise wt.Refused(f'name {name!r} is taken: folder {path} already exists')
    for repo in (hub, home.clone):
        if git(repo, 'rev-parse', '--verify', '--quiet', f'refs/heads/{branch}')[0] == 0:
            raise wt.Refused(f'name {name!r} is taken: branch {branch} already exists in {repo}')
    commit, own = base_of(wt, home.clone, base, home.main), base_of(wt, hub, 'main')
    code, card, _ = git(*((hub, 'show', f'{own}:{home.card}') if home.guest else (home.clone, 'show', f'{commit}:{home.card}')))
    if code != 0:
        raise wt.Refused(f"no card {home.card} in {'the workshop' if home.guest else f'repository {home.repo}'}")
    extra = [repos.clean(p.strip('/'), 'sparse_extra / sparse_read') for p in wt.sparse_extra(card) + wt.sparse_read(card)]
    kind = wt.parse_card(card).get('kind')
    kind = kind if isinstance(kind, str) and wt.NAME.match(kind) else None
    workshop.private(root)
    made = []
    try:
        add(made, hub, path, own, hub_part(wt, home, kind), branch)
        wt.add_exclude(hub, EXCLUDE)
        add(made, home.clone, path / home.mount, commit, folders(wt, home, extra + home.read.get(home.repo, [])), branch)
        link_skills(wt, hub, home, path)
        for neighbour, paths in home.read.items():
            if isinstance(paths, repos.Neighbour):
                where = path / repos.MOUNT / neighbour
                add(made, paths.clone, where, base_of(wt, paths.clone, 'main', paths.main), ['/*', '!/*/', *(f'/{p}' for p in paths)])
    except Exception:
        for repo, where, own_branch in reversed(made):  # all of it was created a moment ago and has no commits of its own
            git(repo, 'worktree', 'remove', '--force', str(where))
            if own_branch:
                git(repo, 'branch', '-D', own_branch)
        raise
    return {'path': str(path), 'branch': branch, 'repo': str(path / home.mount)}
