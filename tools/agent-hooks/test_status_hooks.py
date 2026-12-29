"""Offline tests of the status hooks of launched agents: status-gate.py and recall.py."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_dispatch_hooks import HOOKS, run  # noqa: E402


class StatusGateTests(unittest.TestCase):
    hook = [sys.executable, '-B', str(HOOKS / 'status-gate.py')]

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.status = self.tmp / 'r1.md'
        self.env = {'UML_ROLE': 'lead', 'UML_STATUS': str(self.status), 'UML_TURN_DIR': str(self.tmp / 'turn')}

    def stop(self, active=False, env=None):
        out = run(self.hook, {'hook_event_name': 'Stop', 'session_id': 's1', 'stop_hook_active': active},
                  env or self.env)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout) if out.stdout.strip() else None

    def start_turn(self):
        run(self.hook, {'hook_event_name': 'UserPromptSubmit', 'session_id': 's1'}, self.env)

    def test_missing_status_blocks_once(self):
        self.assertEqual(self.stop()['decision'], 'block')
        self.assertIsNone(self.stop(active=True))

    def test_missing_next_blocks(self):
        self.status.write_text('state: active\n')
        self.assertIn('next', self.stop()['reason'])

    def test_fresh_full_status_passes(self):
        self.start_turn()
        time.sleep(0.05)
        self.status.write_text('updated: now\nstate: active\nnext: check the build\n')
        self.assertIsNone(self.stop())

    def test_status_older_than_turn_blocks(self):
        self.status.write_text('state: active\nnext: x\n')
        old = time.time() - 60
        os.utime(self.status, (old, old))
        self.start_turn()
        self.assertIn('not updated', self.stop()['reason'])

    def test_worker_is_checked_and_ordinary_chat_is_not(self):
        turn = {'UML_TURN_DIR': str(self.tmp / 'turn')}
        self.assertIsNone(self.stop(env=turn))
        self.assertIn('UML_STATUS', self.stop(env={**turn, 'UML_ROLE': 'worker'})['reason'])
        self.status.write_text('state: done\nnext: none\n')  # a worker merges nothing: no shipped needed
        self.assertIsNone(self.stop(env={**self.env, 'UML_ROLE': 'worker'}))

    def finish(self, status, message='Done. Not verified: none.'):
        self.status.write_text(status)
        out = run(self.hook, {'hook_event_name': 'Stop', 'session_id': 's1', 'last_assistant_message': message},
                  {**self.env, 'UML_RUN': 'r1', 'UML_STATE': str(self.tmp)})
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)['reason'] if out.stdout.strip() else None

    def test_done_needs_a_result(self):
        self.assertIn('without a result', self.finish('state: done\nnext: none\nshipped: none\n'))
        for line in ('shipped: 1a2b3c4', 'nothing_to_ship: a question without changes',
                     'needs_owner: merge the look · go or changes · merge'):
            self.assertIsNone(self.finish(f'state: done\nnext: none\n{line}\n'), line)

    def test_shipped_is_really_in_main(self):
        repo, git = self.tmp / 'repo', lambda *a: subprocess.run(
            ['git', '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false', '-C', str(self.tmp / 'repo'), *a],
            check=True, capture_output=True, text=True).stdout.strip()
        repo.mkdir()
        git('init', '-b', 'main')
        git('commit', '--allow-empty', '-m', 'one')
        pushed = git('rev-parse', 'HEAD')
        git('update-ref', 'refs/remotes/origin/main', 'HEAD')
        git('commit', '--allow-empty', '-m', 'two')
        local = git('rev-parse', 'HEAD')
        self.env['UML_HUB'] = str(repo)
        say = lambda shipped: self.finish(f'state: done\nnext: none\nshipped: {shipped}\n')
        for good in (pushed, pushed[:8], f'{pushed[:7]} (storm mode)', f'commit {pushed[:10]}', f'{pushed[:8]} 20261218'):
            self.assertIsNone(say(good), good)  # a direct push is allowed
        for bad in (local[:8], 'deadbee', f'{pushed[:8]}, {local[:8]}'):
            self.assertIn('not in main', say(bad) or '', bad)
        self.assertIn('a commit in main is needed', say('ready'))
        (self.tmp / 'runs').mkdir()
        record = self.tmp / 'runs/r1.json'
        record.write_text(json.dumps({'merged': local}))
        self.assertIsNone(say(local[:8]))
        for old in ('{', '[]', '{}', '{"merged": null}'):  # an old or damaged record: compared with git
            record.write_text(old)
            self.assertIsNone(say(pushed[:8]), old)
        git('update-ref', '-d', 'refs/remotes/origin/main')
        self.assertIsNone(say('deadbee'))  # nothing to compare with: do not lock
        self.env['UML_HUB'] = str(self.tmp / 'gone')
        self.assertIsNone(say('deadbee'))

    def test_shipped_of_an_ordinary_folder_is_looked_up_there(self):
        folder, workshop = self.tmp / 'notes', self.tmp / 'workshop'
        shas = []
        for repo in (folder, workshop):
            repo.mkdir()
            git = lambda *a: subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false', '-C', str(repo), *a],
                                            check=True, capture_output=True, text=True).stdout.strip()
            git('init', '-b', 'main')
            git('commit', '--allow-empty', '-m', repo.name)
            git('update-ref', 'refs/remotes/origin/main', 'HEAD')
            shas.append(git('rev-parse', 'HEAD')[:10])
        self.env.update(UML_HUB=str(workshop), UML_PLAIN=str(folder))
        self.assertIsNone(self.finish(f'state: done\nnext: none\nshipped: {shas[0]}\n'))
        self.assertIn(str(folder), self.finish(f'state: done\nnext: none\nshipped: {shas[1]}\n') or '')
        self.env['UML_PLAIN'] = str(self.tmp)  # no git there: nothing to compare with
        self.assertIsNone(self.finish('state: done\nnext: none\nshipped: 1a2b3c4\n'))

    def test_done_message_names_the_unchecked_and_is_kept(self):
        done = 'state: done\nnext: none\nshipped: 1a2b3c4\n'
        self.assertIn('not verified', self.finish(done, 'All done.'))
        self.assertIsNone(self.finish(done, 'Done.\nNot verified: the phone.'))
        report = self.tmp / 'reports/r1.md'
        self.assertIn('the phone', report.read_text())
        report.write_text('# My plan\nten steps\n')
        self.assertIsNone(self.finish(done, 'Done.\nNot verified: none.'))
        self.assertTrue(report.read_text().startswith('# My plan\nten steps\n'))
        self.assertIn('Not verified: none.', report.read_text())

    def test_needs_owner_form(self):
        base = 'state: active\nnext: x\nneeds_owner: '
        self.assertIn('wrong form', self.finish(base + 'merge?\n'))
        self.assertIn('wrong form', self.finish(base + 'merge · yes\n'))
        for good in ('none', 'merge · yes or no · yes', 'do: install the build on the phone'):
            self.assertIsNone(self.finish(base + good + '\n'), good)


class RecallTests(unittest.TestCase):
    hook = [sys.executable, '-B', str(HOOKS / 'recall.py')]

    def test_prints_brief_status_next_under_1kb(self):
        with tempfile.TemporaryDirectory() as tmp:
            status = Path(tmp) / 'r1.md'
            status.write_text('state: active\nnext: ' + 'ü' * 2000 + '\n')
            out = run(self.hook, {'source': 'compact'}, {'UML_BRIEF': '/b/r1.md', 'UML_STATUS': str(status)})
        self.assertIn('/b/r1.md', out.stdout)
        self.assertIn(str(status), out.stdout)
        self.assertIn('the top open line', out.stdout)
        self.assertLessEqual(len(out.stdout.encode()), 1024 + 1)

    def test_silent_without_brief_or_on_startup(self):
        self.assertEqual(run(self.hook, {'source': 'compact'}).stdout, '')
        self.assertEqual(run(self.hook, {'source': 'startup'}, {'UML_BRIEF': '/b'}).stdout, '')

    def test_restarted_agent_continues_from_next(self):
        with tempfile.TemporaryDirectory() as tmp:
            status = Path(tmp) / 'r1.md'
            status.write_text('state: active\nnext: finish the test\n')
            out = run(self.hook, {'source': 'startup'}, {'UML_BRIEF': '/b', 'UML_STATUS': str(status)}).stdout
        self.assertIn('finish the test', out)

    def test_dispatcher_takes_state_from_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'dispatcher.json').write_text('{"session_id": "D"}')
            env = {'UML_STATE': tmp}
            self.assertIn('dispatch recover', run(self.hook, {'source': 'compact', 'session_id': 'D'}, env).stdout)
            self.assertEqual(run(self.hook, {'source': 'startup', 'session_id': 'D'}, env).stdout, '')
            self.assertEqual(run(self.hook, {'source': 'compact', 'session_id': 'S'}, env).stdout, '')


if __name__ == '__main__':
    unittest.main()
