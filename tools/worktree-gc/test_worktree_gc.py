"""worktree-gc on a temporary repository with an origin and real worktrees: every reason to keep, then removal."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import only_here
import rules
import worktree_gc
from rules import Keep

DAY_AGO = time.time() - 25 * 3600


def sh(repo, *args):
    result = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise AssertionError(f'git {args}: {result.stderr}')
    return result.stdout.strip()


def dead_pid():
    proc = subprocess.Popen([sys.executable, '-c', 'pass'])
    proc.wait()
    return proc.pid


class GcBase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.repo, self.root, self.state = base / 'hub', base / 'copies', base / 'state'
        subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', str(base / 'origin.git')], check=True)
        subprocess.run(['git', 'init', '-q', '-b', 'main', str(self.repo)], check=True)
        for key, value in (('user.email', 't@t'), ('user.name', 't')):
            sh(self.repo, 'config', key, value)
        sh(self.repo, 'remote', 'add', 'origin', str(base / 'origin.git'))
        (self.repo / '.gitignore').write_text('Recordings/\nnode_modules/\n*.sqlite\nLibrary/\n')
        (self.repo / 'a.txt').write_text('a')
        sh(self.repo, 'add', '-A')
        sh(self.repo, 'commit', '-q', '-m', 'init')
        sh(self.repo, 'push', '-q', 'origin', 'main')
        self.paths = ['/somewhere/else']
        for patch in (mock.patch.dict(os.environ, {'UML_WORKTREES': str(self.root), 'UML_STATE': str(self.state)}),
                      mock.patch.object(rules, 'open_paths', lambda: self.paths)):
            patch.start()
            self.addCleanup(patch.stop)

    def copy(self, name, branch=None, light=True, old=True, commit=False, run='stopped', **status):
        """A copy with a closed dispatcher run; run=None — no run at all."""
        path = (self.root if light else self.repo / '.claude/worktrees') / name
        sh(self.repo, 'worktree', 'add', '-q', '-b', branch or f'wt/{name}', str(path), 'main')
        if commit:
            (path / f'{name}.txt').write_text('work')
            sh(path, 'add', '-A')
            sh(path, 'commit', '-q', '-m', name)
        if run:
            self.card(name, path, run, **status)
        if old:
            self.age(path)
        return path

    def age(self, path):
        admin = Path(sh(path, 'rev-parse', '--absolute-git-dir'))
        for marker in (path, path / '.git', admin / 'HEAD', admin / 'logs' / 'HEAD'):
            os.utime(marker, (DAY_AGO, DAY_AGO))

    def card(self, name, path, run_state, role='lead', parent=None, **status):
        for folder in ('runs', 'status', 'reports'):
            (self.state / folder).mkdir(parents=True, exist_ok=True)
        (self.state / 'runs' / f'{name}.json').write_text(json.dumps(
            {'run_id': name, 'worktree': str(path), 'state': run_state, 'role': role, 'parent': parent,
             'report': str(self.state / 'reports' / f'{name}.md')}))
        if status:
            (self.state / 'status' / f'{name}.md').write_text(''.join(f'{k}: {v}\n' for k, v in status.items()))

    def keep(self, path, fresh=None):
        tree = next(t for t in rules.list_worktrees(self.repo) if t.path == path)
        rules.judge(self.repo, tree, self.repo, time.time(), rules.refresh(self.repo) if fresh is None else fresh, rules.open_paths())
        self.tree = tree
        return tree.keep

    def gc(self, *args):
        out = io.StringIO()
        code = worktree_gc.run(worktree_gc.parse(['--repo', str(self.repo), *args]), out)
        return code, out.getvalue()


class KeepTests(GcBase):
    """Each reason alone keeps the copy, and --apply leaves its files in place."""

    def stays(self, path, *reasons):
        self.assertEqual(self.keep(path), list(reasons))
        self.gc('--apply')
        self.assertTrue(path.is_dir())

    def test_uncommitted_and_untracked(self):
        path = self.copy('dirty')
        (path / 'a.txt').write_text('change')
        self.stays(path, Keep.DIRTY)
        path = self.copy('untracked')
        (path / 'new.txt').write_text('new')
        self.stays(path, Keep.DIRTY)

    def test_commits_found_nowhere_else(self):
        self.stays(self.copy('unmerged', commit=True), Keep.NOT_PUSHED)
        self.assertIn('wt/unmerged', sh(self.repo, 'branch'))

    def test_branch_gone_from_origin_is_not_believed(self):
        path = self.copy('gone', commit=True)
        sh(path, 'push', '-q', 'origin', 'wt/gone')
        self.assertEqual(self.keep(path), [])
        self.assertEqual(self.keep(path, fresh=False), [Keep.NOT_PUSHED], 'no connection: only main counts')
        sh(self.repo.parent / 'origin.git', 'branch', '-D', 'wt/gone')
        self.stays(path, Keep.NOT_PUSHED)

    def test_no_connection(self):
        path = self.copy('offline', commit=True)
        sh(path, 'push', '-q', 'origin', 'wt/offline')
        sh(self.repo, 'remote', 'set-url', 'origin', '/nonexistent.git')
        self.stays(path, Keep.NOT_PUSHED)

    def test_unfinished_rebase(self):
        path = self.copy('rebase')
        (Path(sh(path, 'rev-parse', '--absolute-git-dir')) / 'rebase-merge').mkdir()
        self.stays(path, Keep.GIT_BUSY)

    def test_missing_folder_and_broken_git(self):
        path = self.copy('no-folder')
        path.rename(self.root / 'moved')
        self.assertEqual(self.keep(path), [Keep.MISSING])
        path = self.copy('no-git')
        (path / '.git').write_text('gitdir: /nonexistent')
        self.stays(path, Keep.BROKEN)

    def test_open_runs(self):
        for name, state, status in (('running', 'running', {'state': 'active'}), ('silent', 'running', {}),
                                    ('continues', 'merged', {'state': 'active'}), ('idle', 'merged', {'state': 'idle'}),
                                    ('no-status', 'merged', {}), ('done-not-merged', 'running', {'state': 'done'}),
                                    ('asks', 'merged', {'state': 'done', 'needs_owner': 'publish · yes/no · yes'}),
                                    ('stopped-asks', 'stopped', {'state': 'done', 'needs_owner': 'merge · yes/no · yes'})):
            with self.subTest(name=name):
                self.stays(self.copy(name, run=state, **status), Keep.RUN_OPEN)

    def test_lead_with_a_working_worker(self):
        lead = self.copy('lead', run='merged', state='done')
        self.card('worker', self.root / 'worker', 'running', role='worker', parent='lead', state='active')
        self.stays(lead, Keep.RUN_OPEN)
        self.card('worker', self.root / 'worker', 'stopped', role='worker', parent='lead', state='active')
        self.assertEqual(self.keep(lead), [])

    def test_research_without_a_report(self):
        path = self.copy('study', run=None)
        self.card('study', path, 'running', role='research', state='done')
        self.stays(path, Keep.RUN_OPEN)
        (self.state / 'reports/study.md').write_text('result')
        self.assertEqual(self.keep(path), [])

    def test_unreadable_run_card(self):
        path = self.copy('broken')
        (self.state / 'runs/broken.json').write_text('{')
        self.stays(path, Keep.RUN_OPEN)

    def test_process_inside_or_unknown(self):
        path = self.copy('busy')
        for paths in ([str(path / 'projects')], [str(path)]):
            self.paths = paths
            self.stays(path, Keep.IN_USE)
        self.paths = [str(path) + '-2/x']
        self.assertEqual(self.keep(path), [])
        self.paths = None
        self.stays(path, Keep.NO_LSOF)

    def test_fresh_copy_without_a_run(self):
        self.stays(self.copy('fresh', run=None, old=False), Keep.FRESH)
        self.stays(self.copy('chat-a1b2c3', 'claude/chat', light=False, run=None, old=False), Keep.FRESH)

    def test_locks(self):
        for name, reason, why in (('live', f'agent (pid {os.getpid()} now)', Keep.LOCKED), ('manual', 'by hand', Keep.LOCKED_NO_PID)):
            path = self.copy(name)
            sh(self.repo, 'worktree', 'lock', '--reason', reason, str(path))
            self.stays(path, why)

    def test_main_outside_and_caller(self):
        self.assertEqual(self.keep(self.repo), [Keep.MAIN])
        self.stays(self.copy('owner', 'build/x'), Keep.OUTSIDE)
        path = self.copy('mine')
        tree = next(t for t in rules.list_worktrees(self.repo) if t.path == path)
        rules.judge(self.repo, tree, path / 'sub', time.time(), True, ['/x'])
        self.assertEqual(tree.keep, [Keep.CALLER])

    def test_other_repository_inside(self):
        path = self.copy('nested')
        subprocess.run(['git', 'init', '-q', str(path / 'Recordings/other')], check=True)
        self.stays(path, Keep.FILES)

    def test_unreadable_folder(self):
        path = self.copy('closed-folder')
        folder = path / 'Recordings/x'
        folder.mkdir(parents=True)
        folder.chmod(0)
        self.addCleanup(lambda: folder.exists() and folder.chmod(0o755))
        self.stays(path, Keep.FILES)


class RemoveTests(GcBase):
    def test_dry_run_then_apply(self):
        path = self.copy('done', commit=True, run='merged', state='done', needs_owner='none')
        sh(self.repo, 'merge', '-q', '--no-ff', 'wt/done', '-m', 'merge')
        old = self.copy('chat-a1b2c3', 'claude/chat', light=False, run=None)
        code, out = self.gc()
        self.assertEqual(code, 0)
        self.assertIn('remove done', out)
        self.assertTrue(path.exists(), 'dry run must not delete')
        code, out = self.gc('--apply')
        self.assertEqual(code, 0, out)
        self.assertFalse(path.exists() or old.exists())
        self.assertIn('branch wt/done: deleted', out)

    def test_branch_with_unmerged_work_stays(self):
        path = self.copy('pushed', commit=True, run='rejected', state='done')
        sh(path, 'push', '-q', 'origin', 'wt/pushed')
        self.gc('--apply')
        self.assertFalse(path.exists())
        self.assertIn('wt/pushed', sh(self.repo, 'branch'))

    def test_answered_question_does_not_hold(self):
        path = self.copy('answered', run='merged', state='done', needs_owner='merge · yes/no · yes')
        ask = {'run': 'answered', 'raw': 'merge · yes/no · yes', 'status': 'answered'}
        (self.state / 'asks.json').write_text(json.dumps({'items': [ask]}))
        self.assertEqual(self.keep(path), [])

    def test_unique_ignored_files_are_saved(self):
        path = self.copy('films')
        for rel, text in (('Recordings/a/clip.mp4', 'clip'), ('studio.sqlite', 'database'), ('Recordings/same.png', 'frame'),
                          ('node_modules/x/index.js', 'code'), ('Library/real.txt', 'not an engine cache')):
            (path / rel).parent.mkdir(parents=True, exist_ok=True)
            (path / rel).write_text(text)
        (self.repo / 'Recordings').mkdir()
        (self.repo / 'Recordings/same.png').write_text('frame')
        code, out = self.gc('--apply')
        self.assertEqual(code, 0, out)
        self.assertFalse(path.exists())
        kept = self.state / 'kept/films'
        self.assertEqual(sorted(str(p.relative_to(kept)) for p in kept.rglob('*') if p.is_file()),
                         ['Library/real.txt', 'Recordings/a/clip.mp4', 'studio.sqlite'])
        self.assertEqual((kept / 'studio.sqlite').read_text(), 'database')
        self.assertIn(str(kept), out)

    def test_shots_of_checks_go_with_the_copy_and_nothing_else_does(self):
        path = self.copy('shots')
        for rel in ('Recordings/check/a.png', 'Recordings/check/build/app.js', 'Recordings/check.png', 'Recordings/checked/b.png', 'Recordings/film/check/c.png'):
            (path / rel).parent.mkdir(parents=True, exist_ok=True)
            (path / rel).write_text(rel)
        code, out = self.gc('--apply')
        self.assertEqual((code, path.exists()), (0, False), out)
        kept = self.state / 'kept/shots'
        self.assertEqual(sorted(str(p.relative_to(kept)) for p in kept.rglob('*') if p.is_file()), ['Recordings/check.png', 'Recordings/checked/b.png', 'Recordings/film/check/c.png'])

    def test_keys_among_the_shots_still_keep_the_copy(self):
        path = self.copy('keys')
        (path / 'Recordings/check').mkdir(parents=True)
        (path / 'Recordings/check/.env').write_text('A=1')
        self.gc('--apply')
        self.assertTrue((path / 'Recordings/check/.env').is_file())

    def test_a_name_with_a_line_break_is_not_taken_for_its_neighbour(self):
        path = self.copy('breaks')
        (path / 'Recordings').mkdir()
        (self.repo / '.git/info/exclude').write_text('*.clip*\n')
        for name in ('a.clip\r', 'a.clip\n', 'b.clip\r\n'):
            (path / name).write_text('only here' if name == 'a.clip\r' else 'same')
        for name in ('a.clip\n', 'b.clip\n'):
            (self.repo / name).write_text('same')
        code, out = self.gc('--apply')
        self.assertEqual(code, 0, out)
        kept = self.state / 'kept/breaks'
        self.assertEqual({p.name: p.read_text() for p in kept.iterdir()}, {'a.clip\r': 'only here', 'b.clip\r\n': 'same'})

    def test_cache_of_the_site_tool_does_not_hold(self):
        """Wrangler leaves .wrangler/ after a site upload: with the real .gitignore the copy goes, nothing is saved."""
        real = Path(__file__).resolve().parents[2] / '.gitignore'
        (self.repo / '.gitignore').write_text(real.read_text())
        sh(self.repo, 'commit', '-q', '-am', 'ignore')
        path = self.copy('site')
        for folder in ('.wrangler/cache', 'projects/site/.wrangler/cache'):
            (path / folder).mkdir(parents=True)
            (path / folder / 'wrangler-account.json').write_text('{}')
        code, out = self.gc('--apply')
        self.assertEqual(code, 0, out)
        self.assertFalse(path.exists() or (self.state / 'kept/site').exists())

    def test_failed_save_leaves_the_copy(self):
        path = self.copy('films')
        (path / 'studio.sqlite').write_text('new database')
        kept = self.state / 'kept/films/studio.sqlite'
        kept.parent.mkdir(parents=True)
        kept.write_text('another database')
        code, out = self.gc('--apply')
        self.assertEqual(code, 1)
        self.assertIn('another file is already saved', out)
        self.assertEqual(((path / 'studio.sqlite').read_text(), kept.read_text()), ('new database', 'another database'))

    def test_work_begun_after_the_list_is_not_lost(self):
        path = self.copy('late')
        real = worktree_gc.verdict_line

        def line(tree):
            (path / 'new.txt').write_text('just now')
            return real(tree)

        with mock.patch.object(worktree_gc, 'verdict_line', line):
            code, out = self.gc('--apply')
        self.assertEqual(code, 1)
        self.assertIn('not removed late: has uncommitted', out)
        self.assertTrue((path / 'new.txt').exists())

    def test_lock_of_a_dead_agent_is_lifted(self):
        path = self.copy('dead')
        sh(self.repo, 'worktree', 'lock', '--reason', f'agent (pid {dead_pid()} x)', str(path))
        self.assertEqual(self.gc('--apply')[0], 0)
        self.assertFalse(path.exists())

    def test_path_takes_only_the_named_copy(self):
        one, two = self.copy('one'), self.copy('two')
        self.assertEqual(self.gc('--path', str(self.root / 'nope'))[0], 2)
        self.gc('--path', str(one), '--apply')
        self.assertEqual((one.exists(), two.exists()), (False, True))

    def test_branches_flag_deletes_only_merged_unused_branches(self):
        for name in ('worktree-agent-old', 'task/e/1-old', 'keep-me'):
            sh(self.repo, 'branch', name)
        path = self.copy('unmerged', commit=True)
        self.assertIn('to delete (git branch -d): 2', self.gc('--branches')[1])
        self.gc('--branches', '--apply')
        left = sh(self.repo, 'branch', '--format=%(refname:short)').split()
        self.assertEqual(sorted(left), ['keep-me', 'main', 'wt/unmerged'])
        self.assertTrue(path.exists())

    def test_summary_line(self):
        self.copy('a')
        self.copy('b', run='running')
        self.assertRegex(self.gc('--summary')[1].strip(), r'^2 worktree, \d+\.\d GB, can remove 1 \(\d+\.\d GB\)$')

    def test_file_of_keys_is_not_carried_away(self):
        base = Path(self.tmp.name) / 'keys' if hasattr(self, 'tmp') else self.repo.parent / 'keys'
        (base / 'lib/site-packages').mkdir(parents=True)
        (base / 'lib/site-packages/ca.pem').write_text('x')
        self.assertEqual(len(only_here.find(base, self.repo, ['lib/'])), 1)
        (base / '.env').write_text('KEY=1')
        with self.assertRaisesRegex(only_here.Doubt, 'a file of keys'):
            only_here.find(base, self.repo, ['.env'])
        (self.repo / '.env').write_text('KEY=1')
        self.assertEqual(only_here.find(base, self.repo, ['.env']), [], 'the main copy has the same one')

    def test_engine_cache_is_not_saved(self):
        base = self.root / 'uni'
        (base / 'EngineSettings').mkdir(parents=True)
        (base / 'Library').mkdir()
        (base / 'Library/x').write_text('cache')
        (base / '.engine-note').write_text('note')
        ignored = ['Library/', '.engine-note']
        self.assertEqual(len(only_here.find(base, self.repo, ignored)), 2)  # nobody named them: valuable
        (self.repo / 'stacks/engine').mkdir(parents=True)
        described = self.repo / 'stacks/engine/stack.json'
        described.write_text(json.dumps({'marker': 'EngineSettings', 'cache': ['Library'], 'note': {'file': '.engine-note', 'text': 'x'}}))
        self.assertEqual(only_here.find(base, self.repo, ignored), [])
        described.write_text('{')
        with self.assertRaises(only_here.Doubt):
            only_here.find(base, self.repo, ignored)


class OpenPathsTests(unittest.TestCase):
    def test_real_lsof_sees_this_process(self):
        self.assertTrue(rules.in_use(rules.Worktree(Path(os.getcwd())), rules.open_paths() or []))

    def test_no_lsof_is_not_nobody(self):
        with mock.patch.object(subprocess, 'run', side_effect=OSError), mock.patch.object(rules, 'PROC', Path('/nonexistent')):
            self.assertIsNone(rules.open_paths())

    def test_linux_needs_no_lsof(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(rules, 'PROC', Path(tmp)), mock.patch.object(subprocess, 'run', side_effect=OSError):
            (Path(tmp) / 'self/fd').mkdir(parents=True)
            self.assertIsNone(rules.open_paths())
            (Path(tmp) / '7/fd').mkdir(parents=True)
            (Path(tmp) / '7/cwd').symlink_to('/work/copy')
            (Path(tmp) / '7/fd/3').symlink_to('/work/log')
            (Path(tmp) / '7/fd/4').symlink_to('socket:[1]')
            self.assertEqual(sorted(rules.open_paths()), ['/work/copy', '/work/log'])


if __name__ == '__main__':
    unittest.main()
