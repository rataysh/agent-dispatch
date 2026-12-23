"""Offline regression tests of the Claude hooks: never write secrets or invoke git."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / '.claude/hooks' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.secret = load('secret-guard')
        self.fake = 'AKIA' + 'ABCDEFGHIJKLMNOP'

    def denied(self, tool, inp):
        stream = io.StringIO()
        with patch.object(sys, 'stdin', io.StringIO(json.dumps({'tool_name': tool, 'tool_input': inp}))):
            with contextlib.redirect_stdout(stream):
                self.secret.main()
        return 'deny' in stream.getvalue()

    def test_claude_all_edit_tools(self):
        for tool, inp in [('Write', {'content': self.fake}), ('Edit', {'new_string': self.fake}),
                          ('MultiEdit', {'edits': [{'new_string': self.fake}]})]:
            self.assertTrue(self.denied(tool, inp))

    def test_the_secret_guard_is_asked_about_every_edit_tool(self):
        for rel in ('.claude/settings.json', 'tools/dispatch/agent-settings.json', 'tools/dispatch/chat-settings.json'):
            rows = json.loads((ROOT / rel).read_text())['hooks']['PreToolUse']
            asked = '|'.join(r['matcher'] for r in rows if 'secret-guard' in json.dumps(r)).split('|')
            self.assertLessEqual({'Write', 'Edit', 'MultiEdit', 'NotebookEdit'}, set(asked), rel)

    def test_placeholder_and_normal_code(self):
        self.assertFalse(self.denied('Write', {'content': 'api_key = "<token>"\nvalue = 42'}))

    def test_git_guard_documented_payload(self):
        guard = load('git-behind-guard')
        for behind in ['0', '1']:
            stream = io.StringIO()
            data = {'tool_name': 'Bash', 'cwd': str(ROOT), 'tool_input': {'command': 'git commit -m test'}}
            with patch.object(guard, 'git', side_effect=['main', 'origin/main', '', behind]):
                with patch.object(sys, 'stdin', io.StringIO(json.dumps(data))):
                    with contextlib.redirect_stdout(stream):
                        guard.main()
            self.assertEqual('deny' in stream.getvalue(), behind == '1')

    def test_malformed_input_does_not_stop_an_ordinary_chat(self):
        paths = [ROOT / '.claude/hooks' / (name + '.py') for name in
                 ['secret-guard', 'git-behind-guard']]
        for path in paths:
            run = subprocess.run([sys.executable, '-B', str(path)], input='{', text=True, capture_output=True,
                                 env={k: v for k, v in os.environ.items() if not k.startswith('UML_')})
            self.assertEqual(run.returncode, 0, run.stderr)


if __name__ == '__main__':
    unittest.main()
