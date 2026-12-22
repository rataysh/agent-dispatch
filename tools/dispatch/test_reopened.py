"""A merged run whose lead goes on: seen in status, watched, merged a second time."""
import datetime as dt
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import test_dispatch as td  # noqa: E402


class ReopenedBase(td.Base):
    def setUp(self):
        super().setUp()
        self.rid = self.start()["run_id"]
        self.seen = {}

    def merged(self, status="done"):
        run = core.load_run(self.paths, self.rid)
        run["state"] = "merged"
        core.save_run(self.paths, run)
        self.write_status(self.rid, state=status)

    def agent(self, state, at=None):
        self.sh.terminals = [{"handle": "own_1", "paneKey": "tab1:leaf1", "worktreePath": "/tmp/wt"}]
        self.sh.agents = [{"paneKey": "tab1:leaf1", "state": state, "kind": "terminal",
                           "updatedAt": (time.time() if at is None else at) * 1000}]

    def events(self, now=None):
        return core.detect_events(self.paths, core.snapshot(self.sh), self.seen, now=now)

    def status(self):
        return "\n".join(core.cmd_status(self.sh, self.paths))


class TestStatus(ReopenedBase):
    def test_working_agent_or_active_status_is_shown(self):
        for agent, status in (("working", "done"), ("done", "active"), ("working", "active")):
            with self.subTest(agent=agent, status=status):
                self.merged(status)
                self.agent(agent)
                self.assertIn(f"{self.rid} · demo-a · Storm · agent: {agent} · state: {status}", self.status())

    def test_really_finished_is_hidden(self):
        self.merged("done")
        self.agent("done")
        self.assertIn("No runs.", self.status())

    def test_terminals_down_active_status_is_still_shown(self):
        self.merged("active")
        self.sh.term_fail = True
        self.assertIn(f"{self.rid} · demo-a", self.status())
        self.assertIn("The terminals did not answer", self.status())

    def test_stopped_stays_hidden_whatever_the_status_says(self):
        self.merged("active")
        core.cmd_stop(self.sh, self.paths, self.rid)
        self.agent("working")
        self.assertIn("No runs.", self.status())
        self.assertEqual(self.events(), [])


class TestWatch(ReopenedBase):
    def test_working_then_done_waiting_blocked_wakes_once(self):
        for end in ("done", "waiting", "blocked"):
            with self.subTest(end=end):
                self.merged("done")  # the status is still from the first part: only the agent shows it
                self.agent("working")
                self.assertEqual(self.events(), [])
                self.agent(end)
                self.assertIn(f"agent {end}", self.events()[0])
                self.assertEqual(self.events(), [])

    def test_done_after_waiting_is_not_lost(self):
        self.merged("done")
        for state in ("working", "waiting"):
            self.agent(state)
            self.events()
        self.agent("done")
        self.assertIn("agent done", self.events()[0])

    def test_silent(self):
        self.merged("active")
        t0 = dt.datetime.now().timestamp()
        self.agent("working", at=t0)
        self.assertIn("silent for", self.events(now=t0 + 14 * 60)[0])

    def test_gone_terminal(self):
        for status, work_first in (("active", False), ("done", True)):
            with self.subTest(status=status):
                self.seen = {}
                self.merged(status)
                if work_first:
                    self.agent("working")
                    self.events()
                self.sh.terminals, self.sh.agents = [], []
                self.assertIn("the agent's terminal is gone", self.events()[0])
                self.assertEqual(self.events(), [])

    def test_old_finished_run_never_wakes(self):
        self.merged("done")
        self.seen = {"states": {self.rid: "working"}}  # merged in the middle of a turn: old runs are recorded so
        self.agent("done")
        self.assertEqual(self.events(), [])
        self.sh.terminals, self.sh.agents = [], []
        self.assertEqual(self.events(), [])


class TestSend(ReopenedBase):
    def test_done_comes_again_even_if_the_turn_was_shorter_than_a_poll(self):
        for merged in (False, True):
            with self.subTest(merged=merged):
                self.agent("working")
                self.events()
                self.agent("done")
                self.assertIn("agent done", self.events()[0])
                if merged:
                    self.merged("done")
                core.cmd_send(self.sh, self.paths, self.rid, "one more thing")
                self.agent("done", at=time.time() + 1)
                self.assertIn("agent done", self.events()[0])
                self.assertEqual(self.events(), [])

    def test_old_done_is_not_reported_before_the_agent_reads_the_message(self):
        self.merged("done")
        self.agent("done", at=time.time() - 60)
        core.cmd_send(self.sh, self.paths, self.rid, "one more thing")
        self.assertEqual(self.events(), [])
        self.agent("done", at=time.time() + 1)
        self.assertIn("agent done", self.events()[0])

    def test_answer_counts_as_a_message(self):
        self.merged("done")
        self.write_status(self.rid, state="done", needs_owner="question · yes/no · yes")
        self.agent("done", at=time.time() - 60)
        self.events()
        core.cmd_answer(self.sh, self.paths, 1, "go")
        self.agent("done", at=time.time() + 1)
        self.assertIn("agent done", self.events()[0])

    def test_failed_send_is_not_a_message(self):
        self.merged("done")
        self.sh.term_fail = True
        with self.assertRaises(core.DispatchError):
            core.cmd_send(self.sh, self.paths, self.rid, "more")
        self.sh.term_fail = False
        self.agent("done", at=time.time() + 1)
        self.assertEqual(self.events(), [])

    def test_answer_to_a_continuing_lead_is_not_closed_undelivered(self):
        self.merged("active")
        self.write_status(self.rid, state="active", needs_owner="question · yes/no · yes")
        core.cmd_inbox(self.paths)
        self.sh.term_fail = True
        with self.assertRaises(core.DispatchError):
            core.cmd_answer(self.sh, self.paths, 1, "go")


class TestRecover(ReopenedBase):
    def test_lost_terminal_of_a_continuing_lead(self):
        self.merged("active")
        self.assertIn("## Lost (1)", "\n".join(core.cmd_recover(self.sh, self.paths)))
        self.merged("done")
        self.assertIn("All in order", core.cmd_recover(self.sh, self.paths)[0])


class TestSecondMerge(td.MergeBase):
    def test_second_merge_goes_without_a_new_go(self):
        core.cmd_show_first(self.paths, "x", "show me first")
        self.commit(self.wt, "b.txt", "b\n")
        core.cmd_merge(self.sh, self.paths, "x", approved="merge it")
        first = core.load_run(self.paths, "x")["merged"]
        self.commit(self.wt, "c.txt", "c\n")
        core.cmd_merge(self.sh, self.paths, "x")
        run = core.load_run(self.paths, "x")
        self.assertEqual((run["state"], run["approvals"]), ("merged", []))
        self.assertNotEqual(run["merged"], first)
        self.assertEqual(self.origin_log()[:2], ["c.txt", "b.txt"])


if __name__ == "__main__":
    unittest.main()
