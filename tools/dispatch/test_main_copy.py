"""A lead in the main copy: one at a time, back to main."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import test_dispatch as td  # noqa: E402


class MainCopy(td.MergeBase):
    """workspace: main — a lead in the main copy, one per machine."""

    def setUp(self):
        super().setUp()
        for rel, text in (("projects/demo-a/PROJECT.md", "---\nkind: unity\nchecks: test -f ok.txt\nworkspace: main\n---\n"),
                          ("tools/dispatch/agent-settings.json", "{}"), ("tools/agent-hooks/resources.py", ""),
                          ("tools/worktree/new", "")):
            path = self.repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        td.git(self.repo, "add", "-A")
        td.git(self.repo, "commit", "-m", "card")
        td.git(self.repo, "push", "origin", "main")

    def branch(self):
        return self.sh.git(self.repo, "rev-parse", "--abbrev-ref", "HEAD")[1].strip()


class TestMainCopy(MainCopy):
    def test_one_lead_then_back_to_main(self):
        run = self.start()
        self.assertEqual(Path(run["worktree"]).resolve(), self.repo.resolve())
        self.assertEqual(self.branch(), run["branch"])
        with self.assertRaisesRegex(core.DispatchError, "the main copy is busy"):
            self.start()
        self.commit(self.repo, "projects/demo-a/new.txt", "n\n")
        core.cmd_merge(self.sh, self.paths, run["run_id"])
        self.assertEqual(core.cmd_stop(self.sh, self.paths, run["run_id"]), "")
        self.assertEqual(self.branch(), "main")
        self.assertTrue((self.repo / "projects/demo-a/new.txt").is_file())
        self.assertNotIn(run["branch"], self.sh.git(self.repo, "branch")[1])

    def test_worker_goes_to_its_own_copy(self):
        self.assertFalse(self.start(role="worker", scope="projects/demo-a/src", done="test")["main_copy"])
        self.assertEqual(self.branch(), "main")

    def test_dirty_copy_is_not_taken_and_not_returned(self):
        (self.repo / "a.txt").write_text("someone else's edit\n")
        with self.assertRaisesRegex(core.DispatchError, "uncommitted"):
            self.start()
        td.git(self.repo, "checkout", "a.txt")
        run = self.start()
        (self.repo / "a.txt").write_text("work\n")
        self.assertIn("uncommitted", core.cmd_stop(self.sh, self.paths, run["run_id"]))
        self.assertEqual((self.repo / "a.txt").read_text(), "work\n")

    def test_failed_launch_frees_the_copy(self):
        self.sh.term_fail = True
        with self.assertRaises(core.DispatchError):
            self.start()
        self.assertEqual(self.branch(), "main")


if __name__ == "__main__":
    unittest.main()
