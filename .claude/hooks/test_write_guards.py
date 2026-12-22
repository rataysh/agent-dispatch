"""scope-guard, edit-guard: who may write which file."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hook_testkit import HookCase  # noqa: E402


class FakeHub(HookCase):
    def setUp(self):
        super().setUp()
        self.hub = self.tmp / "hub"
        (self.hub / "tools/dispatch").mkdir(parents=True)
        (self.hub / "tools/dispatch/dispatch").write_text("")


class ScopeGuardTests(FakeHub):
    hook = "scope-guard.py"

    def ask(self, path, scope="projects/demo-a,tools/l10n", role="worker", **kw):
        return self.write(path, role, UML_SCOPE=scope, UML_HUB=str(self.hub),
                          UML_STATUS=str(self.state / "status/r1.md"), **kw)

    def test_inside_passes(self):
        for rel in ("projects/demo-a/src/a.js", "tools/l10n/l10n.py", "work/problems/2026-12-18-worker-x.md", "Recordings/a.png"):
            with self.subTest(rel=rel):
                self.assertIsNone(self.ask(self.hub / rel))
        for path in (self.state / "status/r1.md", self.state / "plans/r1.md", "/tmp/x.md"):
            with self.subTest(path=path):
                self.assertIsNone(self.ask(path))

    def test_outside_is_denied(self):
        for path in (self.hub / "projects/demo-b/a.js", self.hub / "projects/demo-a-2/a.js", self.hub / "CLAUDE.md",
                     self.hub / "projects/demo-a/../demo-b/a.js", self.state / "status/other.md",
                     self.tmp / "elsewhere.md"):
            with self.subTest(path=path):
                self.assertIn("outside your write scope", self.ask(path) or "")
        self.assertIsNotNone(self.ask(self.hub / "a.ipynb", tool="NotebookEdit"))
        self.assertIsNotNone(self.ask("../demo-b/a.js", extra={"cwd": str(self.hub / "projects/demo-a")}))

    def test_consents_and_the_check_are_not_written_by_agents(self):
        for part in ("runs/r1.json", "settings/a.json", "dispatcher.json", "asks.json", "validation/r1.md"):
            for scope in (".", ""):
                with self.subTest(part=part, scope=scope):
                    self.assertIn("written only by dispatch itself", self.ask(self.state / part, scope=scope, role="lead") or "")
        self.assertIsNone(self.ask(self.state / "validation/r1.md", role="lead", extra={"agent_id": "a1"}), "the validator subagent")
        self.assertIsNone(self.ask(self.state / "runs/r1.json", role=None))

    def test_whole_copy_and_silence_without_scope_or_role(self):
        self.assertIsNone(self.ask(self.hub / "CLAUDE.md", scope="."))
        self.assertIsNone(self.ask(self.hub / "CLAUDE.md", scope=""))
        self.assertIsNone(self.ask(self.hub / "CLAUDE.md", role=None))
        self.assert_fails_closed()


class ResearchScopeTests(FakeHub):
    hook = "scope-guard.py"

    def test_only_report_and_status(self):
        env = dict(UML_SCOPE="", UML_HUB=str(self.hub), UML_STATUS=str(self.state / "status/r.md"),
                   UML_REPORT=str(self.state / "reports/r.md"))
        for path in (self.state / "status/r.md", self.state / "reports/r.md"):
            self.assertIsNone(self.write(path, "research", **env))
        for path in (self.hub / "docs/a.md", self.hub / "work/problems/a.md", self.hub / "Recordings/a.txt", self.state / "reports/other.md"):
            self.assertIn("only the report", self.write(path, "research", **env) or "")


class EditGuardTests(FakeHub):
    hook = "edit-guard.py"

    def test_dispatcher_writes_only_cards_and_backlogs(self):
        for rel in ("src/a.js", "docs/demo-b.md", "docs/backlog.md.bak", "docs/old/backlog.md", "backlog.md", "src/docs/backlog.md",
                    "docs/backlog.json", "docs/PROJECT.md", "docs/../src/backlog.md", "CLAUDE.md"):
            with self.subTest(rel=rel):
                self.assertIn("the lead's work", self.write(self.hub / "projects/demo-b" / rel, None, session="D") or "")
        self.assertIsNotNone(self.write(self.hub / "projects/docs/backlog.md", None, session="D"))
        for rel in ("projects/demo-b/PROJECT.md", "projects/demo-b/docs/backlog.md", "work/problems/x.md", "docs/a.md"):
            self.assertIsNone(self.write(self.hub / rel, None, session="D"), rel)

    def test_others_pass(self):
        path = self.hub / "projects/demo-b/src/a.js"
        self.assertIsNone(self.write(path, None))
        self.assertIsNone(self.write(path, "lead", session="D"))
        self.assertIsNone(self.write(path, None, session="D", extra={"agent_id": "a1"}))
        self.assertIsNone(self.write(self.tmp / "projects/x/a.js", None, session="D"))  # not a hub
        self.assert_fails_closed()


if __name__ == "__main__":
    unittest.main()
