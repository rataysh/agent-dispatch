"""idle.ts of the plugin: only the dispatcher's chat is compacted early, with the number the agents have."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402
import own_settings  # noqa: E402  (build.py names its folder)


class IdleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.plugin = build.build(cls.root / "market")

    def hook(self, event: str, state: Path, session_id: str, role: str = "") -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if not k.startswith("UML_")} | {"UML_STATE": str(state)} | ({"UML_ROLE": role} if role else {})
        return subprocess.run(["sh", str(self.plugin / "hooks/hook.sh"), event], input=json.dumps({"session_id": session_id}), capture_output=True, text=True, env=env)

    def test_only_the_dispatcher_is_told_it_is_one(self):
        """hook.sh mine: idle.ts asks it before it touches the chat."""
        state = self.root / "role/state"
        state.mkdir(parents=True)
        self.assertEqual(self.hook("mine", state=state, session_id="S1").stdout, "")
        (state / "dispatcher.json").write_text(json.dumps({"session_id": "S1", "program": "claude"}, indent=2))
        self.assertEqual(self.hook("mine", state=state, session_id="S1").stdout, "mine\n")
        self.assertEqual(self.hook("mine", state=state, session_id="S2").stdout, "")
        agent = self.hook("mine", state=state, session_id="S1", role="lead")
        self.assertEqual((agent.returncode, agent.stdout), (0, ""), "a launched agent is never the dispatcher")
        (state / "off").write_text("")
        self.assertEqual(self.hook("mine", state=state, session_id="S1").stdout, "")

    def test_the_dispatcher_is_compacted_as_early_as_agents(self):
        name, number = own_settings.IDLE
        code = (self.plugin / "hooks/idle.ts").read_text()
        self.assertIn(f"const FROM = '{number}'", code)
        self.assertIn(f"$.env.set('{name}'", code)
        self.assertEqual(json.loads((self.plugin / "hooks/hooks.json").read_text())["modules"], ["./idle.ts"])
        self.assertNotIn("modules", json.loads((self.plugin / "hooks/codex.json").read_text()))

    @unittest.skipUnless(shutil.which("claude"), "needs Claude Code")
    def test_the_module_in_the_kit_of_claude_code(self):
        """idle.test.ts: who gets the number, who gives it back, whose own number stays."""
        copy = self.root / "kit" / build.NAME
        shutil.copytree(self.plugin, copy)
        shutil.copy(Path(__file__).with_name("idle.test.ts"), copy / "hooks/idle.test.ts")
        done = subprocess.run(["claude", "plugin", "test", str(copy)], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
