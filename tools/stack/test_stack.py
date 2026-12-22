"""Tests of tools/stack: links of a project to its stack, the rules hook. No network."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stack  # noqa: E402

HUB = Path(__file__).resolve().parents[2]


def write(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class StackCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.hub = Path(tmp.name).resolve() / "hub"
        for rel in ("engine/CLAUDE.md", "engine/settings.json", "engine/skills/scene/SKILL.md", "engine/skills/apk/SKILL.md",
                    "engine/agents/validator.md", "web/CLAUDE.md", "web/settings.json"):
            write(self.hub / "stacks" / rel)
        self.game = self.hub / "projects" / "game"
        self.card("engine")

    def card(self, kind):
        write(self.game / "PROJECT.md", f"---\nkind: {kind}   # what it is\n---\n")

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = stack.main(["--hub", str(self.hub), *args])
        return code, out.getvalue() + err.getvalue()

    def links(self):
        root = self.game / ".claude"
        return {p.relative_to(root).as_posix(): os.readlink(p) for p in root.rglob("*") if p.is_symlink()}


class LinkTests(StackCase):
    def test_links_are_relative_and_complete(self):
        self.assertEqual(self.cli("link", "game")[0], 0)
        self.assertEqual(self.links(), {
            "settings.json": "../../../stacks/engine/settings.json",
            "agents/validator.md": "../../../../stacks/engine/agents/validator.md",
            "skills/apk": "../../../../stacks/engine/skills/apk",
            "skills/scene": "../../../../stacks/engine/skills/scene"})
        self.assertTrue((self.game / ".claude/skills/scene/SKILL.md").is_file())
        self.assertEqual(self.cli("link", "game")[0], 0)  # again: nothing changes
        self.assertEqual(self.cli("check")[0], 0)

    def test_other_stack_and_removed_skill_leave_no_links(self):
        self.cli("link", "game")
        self.card("web")
        self.assertEqual(self.cli("link", "game")[0], 0)
        self.assertEqual(self.links(), {"settings.json": "../../../stacks/web/settings.json"})

    def test_own_files_of_the_project_stay(self):
        write(self.game / ".claude/skills/scene/SKILL.md", "own")
        write(self.game / ".claude/skills/mine/SKILL.md", "mine")
        self.assertEqual(self.cli("link", "game")[0], 0)
        self.assertEqual((self.game / ".claude/skills/scene/SKILL.md").read_text(), "own")
        self.assertTrue((self.game / ".claude/skills/mine/SKILL.md").is_file())

    def test_own_settings_would_hide_the_hooks_of_the_stack(self):
        write(self.game / ".claude/settings.json", "{}")
        code, text = self.cli("link", "game")
        self.assertEqual(code, 1)
        self.assertIn("settings.json", text)
        self.assertEqual((self.game / ".claude/settings.json").read_text(), "{}")

    def test_unknown_stack_names_the_known_ones(self):
        self.card("nope")
        code, text = self.cli("link", "game")
        self.assertEqual(code, 1)
        self.assertIn("engine, web", text)
        self.assertEqual(self.cli("link", "nope")[0], 1)

    def test_check_names_the_missing_link(self):
        self.cli("link", "game")
        (self.game / ".claude/skills/scene").unlink()
        code, text = self.cli("check")
        self.assertEqual(code, 1)
        self.assertIn("skills/scene", text)


class HookTests(StackCase):
    """stacks/hook.sh and stacks/rules.py: the rules reach a session, a broken copy never blocks one."""

    def setUp(self):
        super().setUp()
        for name in ("hook.sh", "rules.py"):
            write(self.hub / "stacks" / name, (HUB / "stacks" / name).read_text(encoding="utf-8"))

    def call(self, *args, event="SessionStart"):
        return subprocess.run(["sh", str(self.hub / "stacks/hook.sh"), *args], text=True, capture_output=True, timeout=20,
                              input=json.dumps({"hook_event_name": event}))

    def test_rules_of_each_stack_reach_session_and_subagent(self):
        for folder in ("engine", "web"):
            write(self.hub / f"stacks/{folder}/CLAUDE.md", f"# rules of {folder}")
            for event in ("SessionStart", "SubagentStart"):
                with self.subTest(stack=folder, event=event):
                    out = json.loads(self.call("rules.py", folder, event=event).stdout)["hookSpecificOutput"]
                    self.assertEqual(out["hookEventName"], event)
                    self.assertIn(f"# rules of {folder}", out["additionalContext"])

    def test_missing_hook_stack_or_input_is_silent(self):
        for args in (("engine/hooks/no-such.py",), ("rules.py", "no-such"), ("rules.py",)):
            with self.subTest(args=args):
                p = self.call(*args)
                self.assertEqual((p.returncode, p.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
