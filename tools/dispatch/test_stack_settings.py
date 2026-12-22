"""dispatch start adds the settings of the project's stack (kind in PROJECT.md) to agent-settings.json."""
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


def commands(data):
    return [h["command"] for groups in data["hooks"].values() for g in groups for h in g["hooks"]]


def hook(command):
    return {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": command}]}]}}


class StackSettingsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.hub = Path(tmp.name)
        (self.hub / "tools/dispatch").mkdir(parents=True)
        (self.hub / "tools/dispatch/agent-settings.json").write_text((REPO / "tools/dispatch/agent-settings.json").read_text())
        for stack in ("web", "engine"):
            (self.hub / "stacks" / stack).mkdir(parents=True)
            (self.hub / "stacks" / stack / "settings.json").write_text(json.dumps(hook(f"sh stacks/hook.sh {stack}/hooks/guard.py")))

    def build(self, kind, hub=None):
        out = core.build_settings(types.SimpleNamespace(hub=hub or self.hub, settings=self.hub), {"kind": kind})
        return json.loads(out.read_text())

    def test_each_kind_gets_the_hooks_of_its_own_stack(self):
        engine, web, hub = (commands(self.build(kind)) for kind in ("engine", "web", "hub"))
        self.assertTrue(any("engine/hooks" in c for c in engine))
        self.assertTrue(any("web/hooks" in c for c in web))
        self.assertFalse([c for c in web if "engine" in c])
        self.assertFalse([c for c in hub if "stacks/" in c])
        self.assertTrue(set(hub) < set(web) and set(hub) < set(engine))  # common hooks stay

    def test_commands_are_the_same_as_in_the_project_so_they_run_once(self):
        stack = json.loads((self.hub / "stacks/engine/settings.json").read_text())
        self.assertTrue(set(commands(stack)) <= set(commands(self.build("engine"))))

    def test_broken_stack_settings_are_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            hub = Path(tmp)
            (hub / "tools/dispatch").mkdir(parents=True)
            (hub / "tools/dispatch/agent-settings.json").write_text('{"hooks": {}}')
            (hub / "stacks/web").mkdir(parents=True)
            (hub / "stacks/web/settings.json").write_text("{")
            with self.assertRaisesRegex(core.DispatchError, "stacks/web/settings.json"):
                self.build("web", hub)


if __name__ == "__main__":
    unittest.main()
