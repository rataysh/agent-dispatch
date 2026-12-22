"""Offline tests of the dispatcher hooks: ask-guard, resources, wake.sh,
hub-hook.sh and tools/dispatch/agent-settings.json. No claude, no terminals, no git writes."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
HOOKS = ROOT / '.claude/hooks'
HERE = Path(__file__).resolve().parent


def load(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem.replace('-', '_'), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(cmd, payload=None, env=None, cwd=None):
    base = {k: v for k, v in os.environ.items() if not k.startswith('UML_')}
    base.pop('CLAUDE_PROJECT_DIR', None)
    base.update(env or {})
    stdin = payload if isinstance(payload, str) else json.dumps(payload or {})
    return subprocess.run(cmd, input=stdin, text=True, capture_output=True, env=base, cwd=cwd, timeout=30)


class DispatcherClaimTests(unittest.TestCase):
    hook = [sys.executable, '-B', str(HOOKS / 'dispatcher-claim.py')]

    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state)
        self.file = self.state / 'dispatcher.json'

    def claim(self, sid, prompt, env=None):
        return run(self.hook, {'session_id': sid, 'prompt': prompt, 'cwd': '/hub', 'hook_event_name': 'UserPromptSubmit'},
                   {'UML_STATE': str(self.state), **(env or {})})

    def test_owner_words_claim(self):
        out = self.claim('B', 'Now you are the dispatcher')
        self.assertEqual(out.returncode, 0)
        sys.path.insert(0, str(ROOT / 'tools/dispatch'))
        from dispatch_core import CLAIM_NOTE as msg
        self.assertIn('about a second', msg)
        data = json.loads(out.stdout)
        self.assertEqual(data['systemMessage'], msg)
        self.assertEqual(data['hookSpecificOutput']['additionalContext'], msg)
        self.assertNotIn('decision', data)  # does not block: the /dispatch skill starts
        d = json.loads(self.file.read_text())
        self.assertEqual((d['session_id'], d['cwd']), ('B', '/hub'))
        self.assertTrue(d['since'])
        self.assertEqual([p.name for p in self.state.iterdir()], ['dispatcher.json'])  # no .tmp
        self.claim('C', '/dispatch')
        self.assertEqual(json.loads(self.file.read_text())['session_id'], 'C')

    def test_other_prompts_and_agents_do_nothing(self):
        for sid, prompt, env in (('B', 'make a mode in demo-b', None), ('B', 'are you the dispatcher?', None),
                                 ('B', 'you are the dispatcher', {'UML_ROLE': 'lead'})):
            out = self.claim(sid, prompt, env)
            self.assertEqual((out.returncode, out.stdout), (0, ''))
        self.assertFalse(self.file.exists())
        for bad in ('{', '[]', '{"prompt": "you are the dispatcher"}'):
            out = run(self.hook, bad, {'UML_STATE': str(self.state)})
            self.assertEqual((out.returncode, out.stdout), (0, ''))
        self.assertFalse(self.file.exists())

    def test_registered_in_root_settings(self):
        cfg = json.loads((ROOT / '.claude/settings.json').read_text())
        cmds = [h['command'] for g in cfg['hooks']['UserPromptSubmit'] for h in g['hooks']]
        self.assertTrue(any('dispatcher-claim.py' in c for c in cmds))


class AskGuardTests(unittest.TestCase):
    hook = [sys.executable, '-B', str(HOOKS / 'ask-guard.py')]

    def test_agent_is_denied_with_status_path(self):
        out = run(self.hook, {'tool_name': 'AskUserQuestion', 'tool_input': {}},
                  {'UML_ROLE': 'worker', 'UML_STATUS': '/s/r1.md'})
        data = json.loads(out.stdout)['hookSpecificOutput']
        self.assertEqual(data['permissionDecision'], 'deny')
        self.assertIn('needs_owner', data['permissionDecisionReason'])
        self.assertIn('/s/r1.md', data['permissionDecisionReason'])

    def test_dispatcher_is_denied_and_ordinary_chat_asks_freely(self):
        state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, state)
        (state / 'dispatcher.json').write_text('{"session_id": "D"}')
        ask = lambda sid: run(self.hook, {'tool_name': 'AskUserQuestion', 'session_id': sid}, {'UML_STATE': str(state)})
        data = json.loads(ask('D').stdout)['hookSpecificOutput']
        self.assertEqual(data['permissionDecision'], 'deny')
        self.assertIn('Ask as text', data['permissionDecisionReason'])
        self.assertEqual((ask('S').returncode, ask('S').stdout), (0, ''))

    def test_registered_for_the_dispatcher(self):
        groups = json.loads((ROOT / '.claude/settings.json').read_text())['hooks']['PreToolUse']
        self.assertTrue(any(g['matcher'] == 'AskUserQuestion' and 'ask-guard.py' in g['hooks'][0]['command'] for g in groups))

    def test_bad_input_passes(self):
        out = run(self.hook, '{', {'UML_ROLE': 'lead'})
        self.assertEqual((out.returncode, out.stdout), (0, ''))


class ResourcesTests(unittest.TestCase):
    def setUp(self):
        self.res = load(HERE / 'resources.py')
        self.limits = self.res.thresholds({})

    def test_verdicts(self):
        cases = [(100, 1, 10, 0, 'ok:'), (30, 1, 10, 0, 'warn:'), (10, 1, 10, 1, 'refuse:'),
                 (100, 25, 10, 1, 'refuse:'), (100, 15, 10, 0, 'warn:')]
        for free, load, cores, code, prefix in cases:
            got = self.res.verdict(free, load, cores, self.limits)
            self.assertEqual(got[0], code, got)
            self.assertTrue(got[1].startswith(prefix), got)
            self.assertNotIn('\n', got[1])

    def test_thresholds_from_env(self):
        limits = self.res.thresholds({'UML_DISK_MIN_GB': '500'})
        self.assertEqual(self.res.verdict(100, 0, 1, limits)[0], 1)

    def test_cli_one_line(self):
        out = run([sys.executable, '-B', str(HERE / 'resources.py'), 'check'], env={'UML_DISK_MIN_GB': '0.001',
                  'UML_DISK_WARN_GB': '0.001', 'UML_LOAD_MAX': '1000', 'UML_LOAD_WARN': '1000'})
        self.assertEqual((out.returncode, out.stdout.count('\n')), (0, 1), out.stdout + out.stderr)
        self.assertTrue(out.stdout.startswith('ok:'))
        bad = run([sys.executable, '-B', str(HERE / 'resources.py'), 'check'], env={'UML_DISK_MIN_GB': 'x'})
        self.assertEqual(bad.returncode, 2)


class FakeHubTests(unittest.TestCase):
    """wake.sh and hub-hook.sh find the hub by their own path: copy them into a fake hub."""

    def setUp(self):
        self.hub = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.hub)
        (self.hub / 'tools/agent-hooks').mkdir(parents=True)
        (self.hub / '.claude/hooks').mkdir(parents=True)
        for name in ('wake.sh', 'hub-hook.sh'):
            shutil.copy(HERE / name, self.hub / 'tools/agent-hooks' / name)

    def test_wake_skips_agents_and_missing_dispatch(self):
        wake = ['sh', str(self.hub / 'tools/agent-hooks/wake.sh')]
        self.assertEqual(run(wake).returncode, 0)
        d = self.hub / 'tools/dispatch/dispatch'
        d.parent.mkdir(parents=True)
        d.write_text('#!/bin/sh\necho "args: $*"\nexit 2\n')
        d.chmod(0o755)
        self.assertEqual((run(wake, env={'UML_ROLE': 'lead'}).returncode, run(wake, env={'UML_ROLE': 'lead'}).stdout),
                         (0, ''))
        self.assertEqual(run(wake, env={'UML_WAKE': '0'}).stdout, '')
        out = run(wake)
        self.assertEqual((out.returncode, out.stdout.strip()), (2, 'args: watch --timeout 3300 --hook-stdin'))
        self.assertEqual(run([*wake, '604800']).stdout.strip(), 'args: watch --timeout 604500 --hook-stdin')

    def test_hub_hook_runs_once(self):
        (self.hub / '.claude/hooks/g.py').write_text('import sys; print("ran:" + sys.stdin.read())\n')
        hook = ['sh', str(self.hub / 'tools/agent-hooks/hub-hook.sh'), 'g.py']
        game = self.hub / 'projects/game'
        game.mkdir(parents=True)
        self.assertEqual(run(hook, 'x', {'CLAUDE_PROJECT_DIR': str(game)}).stdout.strip(), 'ran:x')
        (self.hub / '.claude/settings.json').write_text('{"c": "$CLAUDE_PROJECT_DIR/.claude/hooks/g.py"}')
        self.assertEqual(run(hook, 'x', {'CLAUDE_PROJECT_DIR': str(self.hub)}).stdout, '')


class AgentSettingsTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / 'tools/dispatch/agent-settings.json').read_text())
        self.commands = [h['command'] for groups in self.data['hooks'].values() for g in groups for h in g['hooks']]

    def test_deny_ask_and_no_wake(self):
        self.assertIn('AskUserQuestion', self.data['permissions']['deny'])
        self.assertFalse(any('wake.sh' in c or h.get('asyncRewake') for groups in self.data['hooks'].values()
                             for g in groups for h in g['hooks'] for c in [h['command']]))

    def test_every_root_guard_is_shared_and_files_exist(self):
        root = (ROOT / '.claude/settings.json').read_text()
        for name in ('secret-guard.py', 'git-behind-guard.py', 'subagent-model-guard.py', 'git-guard.py',
                     'publish-guard.py', 'recall.py'):
            self.assertIn(name, root)
            self.assertTrue(any(c.endswith('hub-hook.sh" ' + name) for c in self.commands), name)
        for c in self.commands:
            rel = c.split('}/', 1)[1].split('"', 1)[0]
            self.assertTrue((ROOT / rel).exists(), rel)
        arg = [c.rsplit(' ', 1)[1] for c in self.commands if 'hub-hook.sh' in c]
        self.assertTrue(all((HOOKS / a).exists() for a in arg), arg)

    def test_role_only_guards(self):
        """scope-guard reads UML_SCOPE of the agent; edit-guard is only for the chat of the dispatcher."""
        root = (ROOT / '.claude/settings.json').read_text()
        self.assertTrue(any(c.endswith(' scope-guard.py') for c in self.commands))
        self.assertNotIn('scope-guard.py', root)
        self.assertIn('edit-guard.py', root)
        self.assertFalse(any('edit-guard.py' in c for c in self.commands))

    def test_root_registers_wake_async(self):
        stops = json.loads((ROOT / '.claude/settings.json').read_text())['hooks']['Stop']
        wake = [h for g in stops for h in g['hooks'] if 'wake.sh' in h['command']]
        self.assertEqual(len(wake), 1)
        self.assertEqual((wake[0].get('asyncRewake'), wake[0]['timeout']), (True, 604800))
        self.assertTrue(wake[0]['command'].endswith(' 604800'))  # wake.sh gets the same timeout


if __name__ == '__main__':
    unittest.main()
