"""An owner's request is not lost: without an outcome for over a day it shows in status and recover."""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import wishes as asked  # noqa: E402
import test_audit  # noqa: E402
import test_dispatch as td  # noqa: E402

OLD = time.time() - 25 * 3600


class TestRequests(td.Base):
    def setUp(self):
        super().setUp()
        self.paths.ensure()

    def seen(self):
        return ["\n".join(f(self.sh, self.paths)) for f in (core.cmd_status, core.cmd_recover)]

    def test_only_old_one_without_outcome_is_shown(self):
        asked.add(self.paths, "rename Demo", now=OLD)
        asked.add(self.paths, "a fresh request")
        for out in self.seen():
            self.assertIn("## The owner's requests without an outcome (1)\n- 1 · rename Demo · 25 h", out)
            self.assertNotIn("fresh", out)
        self.assertEqual(len(asked.rows(self.paths)), 2)

    def test_shown_next_to_runs(self):
        self.start()
        asked.add(self.paths, "rename Demo", now=OLD)
        for out in self.seen():
            self.assertIn("rename Demo", out)

    def test_every_outcome_removes_it(self):
        run = self.start()["run_id"]
        for outcome, word in asked.OUTCOMES.items():
            n = asked.add(self.paths, outcome, now=OLD)
            self.assertIn(word, asked.close(self.paths, n, outcome, run))
        self.assertEqual(asked.rows(self.paths), [])
        self.assertNotIn("requests", "".join(self.seen()))
        self.assertEqual(asked.add(self.paths, "more"), 5, "a number is not used twice")

    def test_started_needs_a_real_run(self):
        n = asked.add(self.paths, "x")
        for run in (None, "no-such-run"):
            with self.assertRaises(core.DispatchError):
                asked.close(self.paths, n, "started", run)
        with self.assertRaises(core.DispatchError):
            asked.close(self.paths, 99, "done")
        self.assertEqual(len(asked.rows(self.paths)), 1)

    def test_broken_list_is_named_and_not_overwritten(self):
        path = self.paths.state / "requests.json"
        path.write_text("{")
        with self.assertRaises(core.DispatchError):
            asked.add(self.paths, "x")
        self.assertEqual(path.read_text(), "{")
        for out in self.seen():
            self.assertIn("cannot read the list of requests", out)


class TestCli(test_audit.TestWholeWay):
    test_whole_way = None  # only its hub and the `dispatch` command

    def test_request_to_start(self):
        self.assertIn("request 1", self.cli("request", "a name", "for Demo"))
        self.cli("request", "the second")
        self.assertIn("a name for Demo", self.cli("request"))
        self.cli("start", "--project", "demo-a", "--title", "t", "--task-file", str(self.task), "--request", "9", code=1)
        self.assertNotIn("demo-a-", self.cli("status"), "a wrong number is caught before the start")
        self.assertIn("request 1 — started", self.cli("start", "--project", "demo-a", "--title", "t", "--task-file", str(self.task), "--request", "1"))
        self.assertIn("in the backlog", self.cli("request", "2", "--backlog"))
        self.assertIn("No requests", self.cli("request"))


if __name__ == "__main__":
    unittest.main()
