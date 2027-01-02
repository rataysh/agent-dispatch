"""Reports and records a task names: the agent gets their full path, a researcher may open exactly those, a name that leads nowhere is said at the start."""
import os
import shlex
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import agents  # noqa: E402
import dispatch_core as core  # noqa: E402
import installed  # noqa: E402
import named_files  # noqa: E402

TASK = "Go on from reports/shop-0101-120000.md and `problems/2027-01-01-lead-x.md`; compare with reports/gone.md. See work/problems/y.md and toys-0101-130000."


class TestNamed(installed.Installed):
    def setUp(self):
        super().setUp()
        self.notes = self.folder()
        self.connect(self.notes, checks="test -f a.txt")
        self.reports = self.paths.state / "reports"
        for name in ("reports/shop-0101-120000.md", "reports/toys-0101-130000.md", "reports/secret-0101-140000.md", "problems/2027-01-01-lead-x.md"):
            (self.paths.state / name).parent.mkdir(parents=True, exist_ok=True)
            (self.paths.state / name).write_text(f"text of {name}\n")
        self.named = [str(self.reports / "shop-0101-120000.md"), str(self.paths.state / "problems/2027-01-01-lead-x.md")]

    def begin(self, role, agent="claude"):
        task = self.root / "named.md"
        task.write_text(TASK)
        return core.cmd_start(self.sh, self.paths, "notes", "Storm", str(task), role, agent=agent)

    def test_a_lead_gets_full_paths(self):
        brief = Path(self.begin("lead")["brief"]).read_text()
        for path in (*self.named, str(self.reports / "toys-0101-130000.md")):
            self.assertIn(f"`{path}`", brief)
        self.assertNotIn("secret-0101", brief)

    def test_a_researcher_of_every_program_reads_the_named_and_no_other(self):
        run = self.begin("research")
        for path in self.named:
            self.assertIsNone(self.hook("read-guard", "Read", {"file_path": path}, self.notes), path)
        self.assertIsNotNone(self.hook("read-guard", "Read", {"file_path": str(self.reports / "secret-0101-140000.md")}, self.notes))
        self.assertNotIn("toys-0101-130000.md`", Path(run["brief"]).read_text(), "a run that is only mentioned: its report would sway the opinion")
        run = self.begin("research", "antigravity")
        reads = agents.readable(run)
        for path in self.named:
            self.assertIn(path, reads)
        self.assertFalse([p for p in reads if "secret" in p or "toys-" in p or p == str(self.reports)])

    def test_what_a_researcher_will_not_see_is_said_at_the_start(self):
        said = "\n".join(named_files.warnings(self.paths.state, TASK + " Look through the journal in problems/ too.", "research"))
        for word in ("reports/gone.md", "problems/", "toys-0101-130000"):
            self.assertIn(word, said)
        self.assertNotIn("shop-0101", said)
        self.assertEqual(named_files.warnings(self.paths.state, "No names. work/problems/ of the project.", "research"), [])

    def test_another_computer_gets_their_text(self):
        sent = named_files.attached(self.paths.state, TASK + f" {self.reports}/secret-0101-140000.md")
        for name in ("reports/shop-0101-120000.md", "problems/2027-01-01-lead-x.md", "reports/secret-0101-140000.md"):
            self.assertIn(f"text of {name}", sent)
        self.assertEqual(named_files.attached(self.paths.state, "nothing"), "nothing")


if __name__ == "__main__":
    unittest.main()
