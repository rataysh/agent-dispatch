"""read-guard: a researcher reads its own files and what its brief names, not other agents' work."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hook_testkit import HookCase  # noqa: E402


class ReadGuardTests(HookCase):
    hook = "read-guard.py"

    def setUp(self):
        super().setUp()
        self.copy, self.claude = self.tmp / "copy", self.tmp / "claude"
        for p in ("briefs/me-1.md", "briefs/other-1.md", "status/me-1.md", "status/other-1.md", "reports/other-1.md", "plans/other-1.md", "plans/secret.md", "runs/other-1.json"):
            (self.state / p).parent.mkdir(exist_ok=True)
            (self.state / p).write_text("x")
        (self.state / "briefs/me-1.md").write_text(f"Read the plan `{self.state}/plans/other-1.md`, and the rules.\nThe state is {self.state}.\n")
        for p in (self.copy / "docs", self.claude / "projects/p/other", self.claude / "projects/p/mine/tool-results"):
            p.mkdir(parents=True)

    def ask(self, tool, role="research", cwd=None, **inp):
        return self.call({"tool_name": tool, "tool_input": inp, "cwd": str(cwd or self.copy), "transcript_path": str(self.claude / "projects/p/mine.jsonl")}, role,
                         UML_RUN="me-1", CLAUDE_CONFIG_DIR=str(self.claude), UML_BRIEF=str(self.state / "briefs/me-1.md"),
                         UML_STATUS=str(self.state / "status/me-1.md"), UML_REPORT=str(self.state / "reports/me-1.md"))

    def calls(self):
        s, c = self.state, self.claude
        return [("Read", {"file_path": f"{s}/reports/other-1.md"}), ("Read", {"file_path": f"{s}/plans/secret.md"}), ("Read", {"file_path": f"{c}/projects/p/other.jsonl"}),
                ("Grep", {"pattern": "x", "path": str(s)}), ("Grep", {"pattern": "x", "path": f"{s}/briefs"}), ("Glob", {"pattern": f"{s}/reports/*.md"}), ("Glob", {"pattern": "*.md", "path": f"{s}/status"}),
                ("Bash", {"command": f"cat {s}/briefs/other-1.md"}), ("Bash", {"command": "cat $UML_STATE/runs/other-1.json"}), ("Bash", {"command": f"cd {s} && cat reports/other-1.md"}),
                ("Bash", {"command": f"cd {s}/reports && cat other-1.md"}), ("Bash", {"command": f"grep -r x {s}"}), ("Bash", {"command": f"head {s}/reports/*.md"}), ("Bash", {"command": f"ls {c}/projects/p"})]

    def test_other_agents_files_are_closed(self):
        for tool, inp in self.calls():
            with self.subTest(tool=tool, inp=inp):
                self.assertIn("read-guard", self.ask(tool, **inp) or "")

    def test_own_files_and_named_ones_are_open(self):
        s = self.state
        for tool, inp in (("Read", {"file_path": f"{s}/briefs/me-1.md"}), ("Read", {"file_path": f"{s}/plans/other-1.md"}), ("Read", {"file_path": f"{self.copy}/docs/a.md"}),
                          ("Read", {"file_path": f"{self.claude}/projects/p/mine/tool-results/a.txt"}), ("Grep", {"pattern": "status/", "path": str(self.copy)}), ("Grep", {"pattern": "x"}), ("Glob", {"pattern": "**/*.md"}),
                          ("Bash", {"command": f"cat {s}/plans/other-1.md && cat $UML_STATUS"}), ("Bash", {"command": f"echo x > {s}/reports/me-1.md"}), ("Bash", {"command": "grep -rn reports docs"}),
                          ("Bash", {"command": "ls /usr/bin | head -3"}), ("Bash", {"command": "git log --oneline"})):
            with self.subTest(tool=tool, inp=inp):
                self.assertIsNone(self.ask(tool, **inp))

    def test_only_a_researcher(self):
        for role in ("lead", "worker", None):
            for tool, inp in self.calls()[:8:3]:
                self.assertIsNone(self.ask(tool, role=role, **inp), role)


if __name__ == "__main__":
    unittest.main()
