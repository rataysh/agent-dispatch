"""A closed task is cleaned up by itself: real copies and git, fake terminals."""
import io
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cleanup  # noqa: E402
import dispatch_core as core  # noqa: E402
import test_dispatch as td  # noqa: E402

LATER = 2 * 3600


class TestCleanup(td.MergeBase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict("os.environ", {"UML_WORKTREES": str(Path(self.tmp.name)), "UML_STATE": str(self.paths.state)})
        env.start()
        self.addCleanup(env.stop)
        self.inside = []  # paths held by processes
        lsof = mock.patch.object(cleanup.rules, "open_paths", lambda: ["/else", *self.inside])
        lsof.start()
        self.addCleanup(lsof.stop)
        self.sh.terminals = [{"handle": "own_1", "paneKey": "p1", "worktreePath": str(self.wt)}]
        self.sh.agents = [{"paneKey": "p1", "kind": "terminal", "state": "done"}]
        with core.edit_run(self.paths, "x") as run:
            run.update(terminal="own_1", pane="p1", branch="wt/x")
        td.git(self.wt, "branch", "-m", "wt/x")

    def finish(self, **status):
        self.commit(self.wt, "b.txt", "b\n")
        core.cmd_merge(self.sh, self.paths, "x")
        self.write_status("x", **{"state": "done", "shipped": "b1", **status})

    def sweep(self, **kw):
        return cleanup.sweep(self.sh, self.paths, core.snapshot(self.sh), now=kw.pop("now", time.time() + LATER),
                             sleep=lambda s: None, **kw)

    def closed(self):
        return len(self.sh.term_calls(["terminal", "close"]))

    def test_closed_task_loses_copy_and_terminal(self):
        self.finish()
        self.assertEqual(self.sweep(now=time.time()), {}, "for an hour after the end the terminal waits for the dispatcher")
        self.assertEqual(self.sweep(), {"x": ""})
        self.assertFalse(self.wt.exists())
        self.assertEqual(self.closed(), 1)
        run = core.load_run(self.paths, "x")
        self.assertEqual((run["state"], bool(run["cleaned"])), ("merged", True))
        self.assertEqual(self.sweep(), {})

    def test_open_waiting_or_working_is_untouched(self):
        self.finish()
        for status, agent in (({"state": "active"}, "done"), ({"state": "idle"}, "done"), ({"state": "blocked"}, "done"),
                              ({"state": "done", "needs_owner": "publish · yes/no · yes"}, "done"),
                              ({"state": "done"}, "working"), ({"state": "done"}, "waiting")):
            with self.subTest(status=status, agent=agent):
                self.write_status("x", **status)
                self.sh.agents[0]["state"] = agent
                self.assertEqual(self.sweep(), {})
        self.assertEqual((self.wt.exists(), self.closed()), (True, 0))

    def test_unmerged_work_keeps_copy_and_terminal_and_is_named(self):
        self.finish()
        (self.wt / "new.txt").write_text("forgotten\n")
        self.assertIn("uncommitted", self.sweep()["x"])
        self.assertEqual((self.wt.exists(), self.closed()), (True, 0))
        out = "\n".join(core.cmd_recover(self.sh, self.paths))
        self.assertIn("## Copies of closed tasks not removed (1)", out)
        self.assertIn("uncommitted", out)

    def test_foreign_process_stays_alive(self):
        self.finish()
        self.inside = [str(self.wt.resolve() / "server")]
        self.assertIn("a process works", self.sweep()["x"])
        self.assertTrue(self.wt.exists())

    def test_own_terminal_process_is_waited_for(self):
        self.finish()
        self.inside = [str(self.wt.resolve())]
        real = self.sh.run

        def run(argv, **kw):
            if argv[:3] == ["AGENT_TERM", "terminal", "close"]:
                self.inside = []
            return real(argv, **kw)

        with mock.patch.object(self.sh, "run", run):
            self.assertEqual(self.sweep(), {"x": ""})
        self.assertFalse(self.wt.exists())

    def test_terminal_already_gone_is_not_a_failure(self):
        self.finish()
        real = self.sh.run

        def run(argv, **kw):
            if argv[:3] == ["AGENT_TERM", "terminal", "close"]:
                return 1, json.dumps({"ok": False, "error": {"code": "terminal_handle_stale", "message": "terminal_handle_stale"}}), ""
            return real(argv, **kw)

        with mock.patch.object(self.sh, "run", run):
            self.assertEqual(self.sweep(), {"x": ""})

    def test_run_from_an_earlier_terminal_program_is_closed_and_cleaned(self):
        """Its handle is not ours: nothing to close, and a copy outside today's folder is still known by the run's record."""
        self.finish()
        with core.edit_run(self.paths, "x") as run:
            run.update(terminal="term_5", pane="tab:leaf")
        self.sh.terminals, self.sh.agents = [], []
        with mock.patch.dict("os.environ", {"UML_WORKTREES": str(Path(self.tmp.name) / "new-copies")}):
            self.assertEqual(self.sweep(), {"x": ""})
        self.assertEqual((self.wt.exists(), self.closed()), (False, 0))

    def test_merge_in_progress_postpones(self):
        self.finish()
        with core.file_lock(self.paths.state / "merge.lock"):
            cleanup.sweep_if_due(self.sh, self.paths, core.snapshot(self.sh), now=time.time() + LATER)
        self.assertTrue(self.wt.exists())
        self.assertFalse(cleanup.report_file(self.paths).exists(), "no reason to keep the copy: it tries again")

    def test_main_copy_is_never_taken(self):
        self.finish()
        with core.edit_run(self.paths, "x") as run:
            run.update(main_copy=True, worktree=str(self.repo))
        self.assertEqual(self.sweep(), {})
        self.assertTrue((self.repo / "a.txt").exists())

    def test_unknown_terminals_mean_nothing_is_removed(self):
        self.finish()
        self.assertEqual(cleanup.sweep(self.sh, self.paths, None), {})

    def test_watcher_is_not_held_for_long(self):
        self.finish()
        self.assertEqual(self.sweep(budget=-1), {})
        self.assertTrue(self.wt.exists())

    def test_stop_cleans_at_once_or_says_why(self):
        self.commit(self.wt, "b.txt", "b\n")
        self.assertIn("neither in main", core.cmd_stop(self.sh, self.paths, "x"))
        self.assertTrue(self.wt.exists())
        td.git(self.wt, "push", "origin", "wt/x")
        self.assertEqual(core.cmd_stop(self.sh, self.paths, "x"), "the copy is removed")
        self.assertFalse(self.wt.exists())

    def test_watcher_sweeps(self):
        self.finish()
        old = time.time() - LATER
        with core.edit_run(self.paths, "x") as run:
            run.update(started=None, merged_at=None)
        os.utime(self.paths.status / "x.md", (old, old))
        clock, err = td.Clock(), io.StringIO()
        core.cmd_watch(self.sh, self.paths, 100, 20, clock=clock, sleep=clock.sleep, err=err)
        self.assertFalse(self.wt.exists())
        self.assertNotIn("is gone", err.getvalue())
        self.assertIn("at", json.loads((self.paths.state / "cleanup.json").read_text()))

    def test_preview_removes_nothing(self):
        self.finish()
        self.inside = [str(self.wt.resolve())]
        self.assertIn("remove ", cleanup.preview(self.paths, core.snapshot(self.sh))[0])
        self.assertEqual((self.wt.exists(), self.closed()), (True, 0))


if __name__ == "__main__":
    unittest.main()
