"""Waiting is not hanging: a named time, background work, one reminder to the agent before the dispatcher is woken, one mark for one silence."""
import datetime as dt
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import waits  # noqa: E402
import test_dispatch as td  # noqa: E402
import test_wakeups  # noqa: E402

MIN = 60


class Quiet(td.Base):
    agent, watch = test_wakeups.TestWatcher.agent, test_wakeups.TestWatcher.watch

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("UML_SILENT_MIN", None)
        self.rid, self.clock, self.hooks = self.start()["run_id"], td.Clock(), []
        self.wall0 = dt.datetime(2026, 12, 25, 21, 0).timestamp()
        self.copy = Path(tempfile.mkdtemp(dir=self.paths.state))
        with core.edit_run(self.paths, self.rid) as r:
            r.update(started=dt.datetime.fromtimestamp(self.wall0).astimezone().isoformat(), worktree=str(self.copy))
        self.agent("working")
        self.says()

    def at(self, path):
        when = self.wall0 + self.clock.t
        os.utime(path, (when, when))

    def says(self, **kv):
        self.write_status(self.rid, **{"state": "active", **kv})
        self.at(self.paths.status / f"{self.rid}.md")

    def parked(self):
        self.agent("working")
        self.sh.agents[0]["parked"] = True

    def reminders(self):
        return [c[c.index("--text") + 1] for c in self.sh.term_calls(["terminal", "send"]) if "reminder" in " ".join(c)]

    def run_for(self, minutes, at=None):
        """(events, minute of the last one) for so long."""
        end, out, when = self.clock.t + minutes * MIN, [], None
        while end - self.clock.t > 3 * MIN:
            code, err, _ = self.watch(timeout=end - self.clock.t, at=at)
            at = {}
            if "silent" in err:
                out.append(err)
                when = self.clock.t / MIN
        return out, when


class TestWaits(Quiet):
    def test_until_the_named_time_it_is_quiet_and_then_one_mark(self):
        self.says(waits_for="the render until 21:36")
        self.assertEqual((self.run_for(36)[0], self.reminders()), ([], []))
        events, when = self.run_for(120)
        self.assertEqual((len(events), len(self.reminders())), (1, 1), events)
        self.assertIn("did not answer a reminder", events[0])
        self.assertIn("the render until 21:36", events[0])
        self.assertTrue(44 < when < 50, when)

    def test_files_that_never_stop_changing_do_not_hide_a_hang(self):
        log = self.copy / "server.log"
        log.write_text("x")
        ahead = self.wall0 + 100 * 3600  # changes all the time
        os.utime(log, (ahead, ahead))
        events, when = self.run_for(240)
        self.assertEqual((len(events), len(self.reminders())), (1, 1), events)
        self.assertTrue(70 < when < 90, when)

    def test_an_agent_that_answers_does_not_wake_the_dispatcher(self):
        for path in (0, 1):
            events, _ = self.run_for(25, at={14 * MIN: lambda: (self.agent("working"), self.says())})
            self.assertEqual((events, len(self.reminders())), ([], path + 1))
            self.agent("working")

    def test_a_turn_over_with_background_work(self):
        self.parked()
        self.assertEqual((self.run_for(55)[0], self.reminders()), ([], []))
        self.assertEqual(len(self.run_for(180)[0]), 1)

    def test_files_that_change_are_work_and_files_that_stop_are_not(self):
        """23.12: the process was alive for 13 minutes, its files did not change."""
        file = self.copy / "out" / "frame.png"
        file.parent.mkdir()

        def draw():
            file.write_text("x")
            self.at(file)
        self.assertEqual(self.run_for(48, at={m * MIN: draw for m in range(5, 50, 5)})[0], [])
        self.assertEqual(self.reminders(), [])
        self.assertEqual(len(self.run_for(60)[0]), 1)

    def test_the_folder_of_git_is_not_work(self):
        (self.copy / ".git").mkdir()
        (self.copy / ".git" / "x").write_text("x")
        self.assertEqual(waits.touched(self.copy, 0), 0)

    def test_an_undelivered_reminder_wakes_at_once(self):
        real = self.sh.term
        self.sh.term = lambda *a: (_ for _ in ()).throw(core.DispatchError("gone")) if a[:2] == ("terminal", "send") else real(*a)
        events, when = self.run_for(30)
        self.assertEqual(len(events), 1)
        self.assertLess(when, 14)

    def test_a_message_after_the_promise_is_new_work(self):
        self.says(waits_for="the render until 23:00")
        core.write_json(self.paths.sent / f"{self.rid}.json", self.wall0 + 1)
        self.assertEqual(len(self.run_for(40)[0]), 1)

    def test_an_old_program_and_an_old_state(self):
        core.write_json(self.paths.watch_seen, {"silent": [self.rid]})
        self.assertEqual(self.run_for(40)[0], [], "told before the update, not told again")


class TestTime(unittest.TestCase):
    def test_forms(self):
        at = dt.datetime(2026, 12, 25, 23, 50).timestamp()
        for text, want in (("the build until 00:10", dt.datetime(2026, 12, 26, 0, 10)), ("x until 23:40", dt.datetime(2026, 12, 25, 23, 40)),
                           ("the slot until 2026-12-26 15:00", dt.datetime(2026, 12, 26, 15)), ("x until 25:99", None), ("until 21:00", None), ("the build", None), (None, None), ("none", None)):
            self.assertEqual(waits.until(text, at), want and want.timestamp(), text)

    def test_a_promise_for_weeks_is_not_believed(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = core.Paths(state=Path(tmp), hub=Path(tmp))
            paths.ensure()
            (paths.status / "r.md").write_text("x")
            day = (dt.date.today() + dt.timedelta(days=9)).isoformat()
            self.assertIsNone(waits.promised(paths, "r", {"waits_for": f"x until {day} 10:00"}))
            soon = time.strftime("%H:%M", time.localtime(time.time() + 600))
            self.assertTrue(waits.promised(paths, "r", {"waits_for": f"x until {soon}"}))


if __name__ == "__main__":
    unittest.main()
