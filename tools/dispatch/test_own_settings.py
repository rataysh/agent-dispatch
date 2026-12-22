"""own_settings.py: own hooks and bans are only added to the shared ones; damage is an error."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import own_settings  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def group(command, matcher='Bash'):
    return {'matcher': matcher, 'hooks': [{'type': 'command', 'command': command}]}


class OwnSettingsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.hub = Path(tmp.name)
        self.write('tools/dispatch/chat-settings.json', {'hooks': {'PreToolUse': [group('shared')]}})
        self.write('tools/dispatch/agent-settings.json', {'permissions': {'deny': ['Ask']}, 'hooks': {'PreToolUse': [group('agent')]}})

    def write(self, rel, data):
        path = self.hub / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data))

    def agent(self):
        """The agent's settings without the hooks of its terminal (terminals.for_claude), which every Claude agent gets."""
        data = json.loads(core.build_settings(core.Paths(self.hub, self.hub), {'kind': 'web'}, None).read_text())
        groups = {e: [g for g in gs if g['hooks'][0]['command'] != core.terminals.HOOK] for e, gs in data['hooks'].items()}
        data['hooks'] = {e: gs for e, gs in groups.items() if gs}
        return data

    def test_without_own_file_only_shared(self):
        (self.hub / 'settings').mkdir()
        self.assertEqual(json.loads(own_settings.chat(self.hub)), {'hooks': {'PreToolUse': [group('shared')]}})
        self.assertEqual(self.agent()['hooks'], {'PreToolUse': [group('agent')]})

    def test_own_is_added_after_shared(self):
        (self.hub / 'settings').mkdir()
        self.write('hub-settings.json', {'chat': {'hooks': {'PreToolUse': [group('mine')], 'Stop': [group('end')]}},
                                         'agents': {'permissions': {'deny': ['X']}, 'hooks': {'PreToolUse': [group('mine2')]}}})
        self.assertEqual(json.loads(own_settings.chat(self.hub))['hooks'],
                         {'PreToolUse': [group('shared'), group('mine')], 'Stop': [group('end')]})
        got = self.agent()
        self.assertEqual(got['hooks']['PreToolUse'], [group('agent'), group('mine2')])
        self.assertEqual(got['permissions']['deny'], ['Ask', 'X'])

    def test_window_of_compaction(self):
        (self.hub / 'settings').mkdir()
        self.write('hub-settings.json', {'chat': {'autoCompactWindow': 300000}, 'agents': {'autoCompactWindow': 200000}})
        self.assertEqual(json.loads(own_settings.chat(self.hub))['autoCompactWindow'], 300000)
        self.assertEqual(self.agent()['autoCompactWindow'], 200000)
        for bad in ('300k', 99999, True, None):
            self.write('hub-settings.json', {'agents': {'autoCompactWindow': bad}})
            with self.subTest(bad=bad), self.assertRaises(core.DispatchError):
                self.agent()

    def test_damage_stops_the_start(self):
        (self.hub / 'settings').mkdir()
        for text in ('{', '[]', '{"agents": []}', '{"other": {}}', '{"agents": {"env": {}}}', '{"agents": {"hooks": {"Stop": {}}}}'):
            self.write('hub-settings.json', text)
            with self.subTest(text=text), self.assertRaises(core.DispatchError):
                self.agent()

    def test_chat_file_is_up_to_date(self):
        self.assertEqual((ROOT / own_settings.CHAT).read_text(encoding='utf-8'), own_settings.chat(ROOT),
                         'python3 tools/dispatch/own_settings.py')


if __name__ == '__main__':
    unittest.main()
