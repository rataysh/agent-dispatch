"""subagent-model-guard.py on Bash: an agent starts only by `dispatch start`."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hook_testkit import HookCase  # noqa: E402


class LaunchGuardTests(HookCase):
    hook = "subagent-model-guard.py"

    def test_direct_launches_are_denied_with_the_right_command(self):
        for cmd in ("orca agent launch --agent codex --model gpt-6.3-astra --prompt x",
                    "/Applications/Orca.app/Contents/Resources/bin/orca --json agent launch --agent claude",
                    'orca terminal create --worktree active --command "cd x && UML=1 claude --settings a.json hi"',
                    "orca terminal create --command=agy", "orca worktree create --name x --agent claude",
                    "orca orchestration worker-start --agent claude", "claude -p hi",
                    "target/release/agent-term terminal create --worktree path:. --command 'claude hi'", "nohup codex exec 'hi' &",
                    "cd /tmp && agy -p hi > out.txt", "codex --model x hi", "echo hi | claude --print"):
            with self.subTest(cmd=cmd):
                said = self.bash(cmd, role=None, session="D") or ""
                self.assertIn("past the dispatcher", said)
                self.assertIn("dispatch start", said)
        self.assertIsNotNone(self.bash("codex exec hi", role="lead"))

    def test_the_rest_passes(self):
        for cmd in ("tools/dispatch/dispatch start --project hub --title 'orca agent launch' --task-file t.md --agent codex",
                    "orca agent list --json", "orca agent read x", "orca terminal create --command 'npm run dev'",
                    "orca worktree create --name x", "orca agent launch --help", "codex --version", "codex features list",
                    "agy models", "claude mcp list", "grep -r 'claude -p' docs", "git commit -m 'codex exec'"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash(cmd, role=None, session="D"))

    def test_owner_chats_pass(self):
        self.assertIsNone(self.bash("orca agent launch --agent codex", role=None))
        self.assertIsNone(self.call({}, "lead", raw="{"))


if __name__ == "__main__":
    unittest.main()
