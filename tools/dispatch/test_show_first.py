"""Verified work merges by itself; only work the owner said "show me first" about waits."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import test_dispatch as td  # noqa: E402


class TestShowFirst(td.MergeBase):
    def card(self, text):
        self.other_push("projects/demo-a/PROJECT.md", f"---\nkind: web\nchecks: test -f ok.txt\n{text}\n---\n")

    def merge(self, **kw):
        return core.cmd_merge(self.sh, self.paths, "x", **kw)

    def refused(self, why, **kw):
        before = self.origin_log()
        with self.assertRaisesRegex(core.DispatchError, why):
            self.merge(**kw)
        self.assertEqual(self.origin_log(), before)

    def test_checked_work_merges_without_go(self):
        """Fixed and verified — merge it yourself; the old card field no longer holds it."""
        self.card("ship_alone: false")
        self.commit(self.wt, "b.txt", "b\n")
        self.merge()
        self.assertIn("b.txt", self.origin_log())

    def test_show_first_waits_for_go_then_merges_alone(self):
        core.cmd_show_first(self.paths, "x", "show me first")
        self.commit(self.wt, "b.txt", "b\n")
        self.refused("asked to see it first: \"show me first\"")
        self.merge(approved="merge it")
        self.assertEqual(core.load_run(self.paths, "x")["approvals"], [])
        self.commit(self.wt, "c.txt", "c\n")
        self.merge()
        with self.assertRaisesRegex(core.DispatchError, "already in main"):
            core.cmd_show_first(self.paths, "x", "show me")

    def test_show_first_said_during_checks_stops_the_push(self):
        self.commit(self.wt, "b.txt", "b\n")
        real = self.sh.run

        def run(argv, **kw):
            if argv[:2] == ["/bin/sh", "-c"] and "ok.txt" in argv[2]:
                core.cmd_show_first(self.paths, "x", "show me first")
            return real(argv, **kw)

        with mock.patch.object(self.sh, "run", run):
            self.refused("asked to see it first")


class TestInherits(td.Base):
    def test_worker_of_such_a_lead_inherits_it(self):
        with mock.patch.object(core, "parent_run", lambda paths: {"run_id": "x", "scope_paths": ["projects/demo-a"], "show_first": "show me"}):
            run = self.start(role="worker", scope="projects/demo-a/src", done="a test")
        self.assertEqual(run["show_first"], "show me")


if __name__ == "__main__":
    unittest.main()
