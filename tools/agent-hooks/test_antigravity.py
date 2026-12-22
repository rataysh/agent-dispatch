"""antigravity.py: the hub guards see Antigravity's tool calls; its own chats are not touched."""
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".claude/hooks"))
from hook_testkit import copy_hub, demo, git_repo, sh  # noqa: E402

CONFIG = ROOT / ".agents/hooks.json"


class AntigravityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=os.path.realpath("/var/tmp"))
        self.addCleanup(tmp.cleanup)
        self.state = Path(os.path.realpath(tmp.name))
        self.hub = git_repo(copy_hub(self.state / "hub"))
        shutil.copytree(ROOT / "tools/agent-hooks", self.hub / "tools/agent-hooks", ignore=shutil.ignore_patterns("test*", "__pycache__"))
        demo.connect(self.hub)
        sh(self.hub, "git", "add", "-A")
        sh(self.hub, "git", "commit", "-m", "hub")
        sh(self.hub, "git", "update-ref", "refs/remotes/origin/main", "HEAD")
        self.status, self.report = self.state / "status.md", self.state / "report.md"

    def call(self, event, role="research", **data):
        """The command of .agents/hooks.json itself, from its folder, as Antigravity runs it."""
        entry = json.loads(CONFIG.read_text())["hub-guards"][event][0]
        command = (entry.get("hooks") or [entry])[0]["command"]
        env = {k: v for k, v in os.environ.items() if not k.startswith(("UML_", "CLAUDE_"))}
        env.update(UML_STATE=str(self.state), UML_HUB=str(self.hub), UML_SCOPE="", UML_RUN="r", UML_PROJECT="hub",
                   UML_STATUS=str(self.status), UML_REPORT=str(self.report), UML_TURN_DIR=str(self.state / "turn"),
                   UML_SETTINGS=str(ROOT / "tools/dispatch/agent-settings.json"))
        if role:
            env["UML_ROLE"] = role
        p = subprocess.run(["/bin/sh", "-c", command], cwd=CONFIG.parent, env=env, text=True, capture_output=True, timeout=60,
                           input=json.dumps({"hookEventName": event, "conversationId": "c", "cwd": str(ROOT), **data}))
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def tool(self, name, role="research", **args):
        return self.call("PreToolUse", role, toolCall={"name": name, "args": args})

    def test_commands(self):
        out = self.tool("run_command", "lead", CommandLine="git push --force")
        self.assertEqual(out["decision"], "deny")
        self.assertIn("[git-guard]", out["reason"])
        self.assertIn("must not commit", self.tool("run_command", CommandLine="git commit -m x")["reason"])
        self.assertIn("dispatch start", self.tool("run_command", CommandLine="codex exec hi")["reason"])
        self.assertEqual(self.tool("run_command", CommandLine="git log -3"), {})

    def test_batch_edit_is_read(self):
        out = self.tool("edit_file", "lead", Path=str(self.hub / "a.py"), Edits=[{"Target": "x", "Replacement": "k = '" + "AKIA" + "QWERTYUIOPASDFGH'"}])
        self.assertIn("AWS key", out.get("reason", ""))

    def test_files(self):
        for name in ("write_file", "edit_file"):
            self.assertEqual(self.tool(name, Path=str(self.hub / "CLAUDE.md"), Content="x")["decision"], "deny")
            self.assertEqual(self.tool(name, Path=str(self.report), Content="x"), {})

    def test_turn_needs_a_status_once(self):
        self.call("PreInvocation", invocationNum=0)
        out = self.call("Stop", continuationActive=False)
        self.assertEqual(out["decision"], "continue")
        self.assertIn("Status not accepted", out["reason"])
        self.assertEqual(self.call("Stop", continuationActive=True), {})
        self.status.write_text("state: done\nnext: none\n")
        self.assertIn("done without a report", self.call("Stop")["reason"])
        self.report.write_text("report")
        self.assertEqual(self.call("Stop"), {})

    def test_owner_chat_and_unknown_tools_pass(self):
        self.assertEqual(self.tool("run_command", None, CommandLine="git push --force"), {})
        self.assertEqual(self.tool("view_file", Path="/x"), {})


if __name__ == "__main__":
    unittest.main()
