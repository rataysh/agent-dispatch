"""The watcher: no extra wake-ups and no lost events; the reason of a permission window comes from the screen."""
import datetime as dt
import fcntl
import shutil
import io
import json
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import test_dispatch as td  # noqa: E402

DIALOG = ["⏺ Bash(npm test)", "────────────────────", " Bash command", "", "   rm -rf build && npm run build", "   Build again", "",
          " Do you want to proceed?", " ❯ 1. Yes", "   2. Yes, and don't ask again", "   3. No", "", " Esc to cancel"]


class TestTexts(td.Base):
    def test_words_of_an_agent_cannot_draw_or_turn_the_line_around(self):
        self.assertEqual(core.clip("a\x1b[2J b\x07\n\tc \u202eevil \u200d é", 99), "a[2J b c evil \u200d é")
        self.assertEqual(core.clip("x\r\ny", 9), "x y")

    def test_two_writers_of_one_file_do_not_break_each_other(self):
        path, wrong = self.paths.state / "x.json", []

        def write(n):
            for _ in range(150):
                try:
                    core.write_json(path, {"n": [n] * 200})
                except OSError as e:
                    wrong.append(e)
        both = [threading.Thread(target=write, args=(n,)) for n in (1, 2)]
        [t.start() for t in both]
        [t.join() for t in both]
        self.assertEqual((wrong, len(core.read_json(path, {})["n"]), list(self.paths.state.glob(".x.json*"))), ([], 200, []))


class TestWatcher(td.Base):
    def setUp(self):
        super().setUp()
        self.rid = self.start()["run_id"]
        self.clock = td.Clock()
        self.wall0 = time.time()
        self.hooks = []

    def agent(self, state, msg="Unrelated text of the last answer"):
        self.sh.terminals = [{"handle": "own_1", "paneKey": "tab1:leaf1"}]
        self.sh.agents = [{"paneKey": "tab1:leaf1", "state": state, "kind": "terminal", "lastAssistantMessage": msg,
                           "updatedAt": (self.wall0 + self.clock.t) * 1000}]

    def watch(self, timeout=3300, at=None):
        """at — {second: action}: what changes while the watcher waits."""
        err, at, start = io.StringIO(), dict(at or {}), self.clock.t

        def sleep(s):
            self.clock.sleep(s)
            for t in [t for t in at if self.clock.t - start >= t]:
                at.pop(t)()
        code = core.cmd_watch(self.sh, self.paths, timeout=timeout, interval=20, clock=self.clock, sleep=sleep, err=err,
                              wall=lambda: self.wall0 + self.clock.t)
        return code, err.getvalue(), self.clock.t - start

    def ask(self, state="done"):
        self.write_status(self.rid, state=state, needs_owner="merge · yes/no · yes")

    def test_question_and_end_of_the_same_turn_wake_once(self):
        self.agent("working")
        code, err, t = self.watch(at={30: self.ask, 130: lambda: self.agent("done", "Result")})
        self.assertIn("new question: **1**", err)
        self.assertIn("agent done — Result", err)
        code, err, _ = self.watch(timeout=400)
        self.assertNotIn("question", err)
        self.assertNotIn("agent", err)

    def test_question_of_a_lead_that_goes_on_is_not_held_long(self):
        self.agent("working")
        code, err, t = self.watch(at={30: lambda: self.ask("active")})
        self.assertIn("new question", err)
        self.assertLess(t, 240)
        self.agent("done", "Result")
        self.assertIn("agent done — Result", self.watch()[1])  # a later end of the turn is not lost

    def test_held_question_survives_another_event_and_watcher_restart(self):
        self.agent("working")
        self.ask()
        seen = {}
        self.assertEqual(core.detect_events(self.paths, core.snapshot(self.sh), seen), [])
        core.write_json(self.paths.watch_seen, seen)  # the watcher left on another event
        self.agent("done")
        self.assertIn("new question", self.watch()[1])

    def test_question_opened_by_a_foreign_answer_is_not_lost(self):
        """`answer` to one question itself opens another lead's question — the watcher used to say nothing about it."""
        self.agent("done")
        self.watch()
        self.ask()
        with self.assertRaises(core.DispatchError):
            core.cmd_answer(self.sh, self.paths, 77, "go")
        self.assertIn("new question", self.watch()[1])

    def test_question_already_shown_in_inbox_does_not_wake(self):
        self.agent("done")
        self.watch()
        self.ask()
        with mock.patch.dict("os.environ"):
            os.environ.pop("UML_ROLE", None)
            core.cmd_inbox(self.paths)
        self.assertNotIn("question", self.watch(timeout=400)[1])

    def test_permission_window_gives_its_reason(self):
        real = self.sh.term_result
        screen = DIALOG

        def answer(args):
            if args[:2] == ["terminal", "read"]:
                return {"terminal": {"tail": screen, "source": "screen"}}
            return real(args)
        self.sh.term_result = answer
        self.agent("waiting")
        err = self.watch()[1]
        self.assertIn("rm -rf build && npm run build", err)
        self.assertIn("Do you want to proceed?", err)
        self.assertNotIn("Unrelated", err)
        self.agent("working")
        self.watch(timeout=200)
        screen = ["❯"]
        self.agent("waiting")
        err = self.watch()[1]
        self.assertIn("the reason on the screen is not recognised", err)
        self.assertNotIn("Unrelated", err)

    def test_silence_wakes_only_when_the_agent_has_something_to_do(self):
        self.agent("working")
        for status in ({"state": "done"}, {"state": "idle"}, {"state": "active", "needs_owner": "merge · yes/no · yes"}):
            with self.subTest(status=status):
                self.agent("working")
                self.write_status(self.rid, **status)
                core.write_json(self.paths.watch_seen, {"asks": [1]})
                self.assertNotIn("silent", self.watch(timeout=3000)[1])
        core.write_json(self.paths.sent / f"{self.rid}.json", time.time() + 1)  # a message after that status: now it has
        self.assertIn("silent for", self.watch(timeout=3600)[1])

    def test_finished_work_wakes_even_if_the_terminal_says_working(self):
        """A published page leaves a watch in Claude Code: the turn is over, the terminal says "working" for ever."""
        self.write_status(self.rid, state="done", shipped="abc1234")
        for merged in (False, True):
            with self.subTest(merged=merged):
                self.agent("working", "Result")
                core.write_json(self.paths.watch_seen, {"states": {self.rid: "working"}})
                if merged:
                    with core.edit_run(self.paths, self.rid) as r:
                        r.update(state="merged", merged="abc1234")
                code, err, t = self.watch(timeout=3600)
                self.assertIn("agent done — Result", err)
                self.assertLess(t, 300)
                self.assertNotIn("agent done", self.watch(timeout=1800)[1])  # once

    def test_question_of_a_finished_agent_is_not_held_by_a_page_watch(self):
        self.agent("working")
        self.ask()
        code, err, t = self.watch(timeout=3600)
        self.assertIn("new question", err)
        self.assertLess(t, 300)

    def test_work_merged_and_finished_while_nobody_watched_still_wakes(self):
        """The dispatcher was answering in its chat, so no watcher stood when the lead merged and ended its turn."""
        self.agent("working")
        self.watch(timeout=200)
        with core.edit_run(self.paths, self.rid) as r:
            r.update(state="merged", merged="abc1234")
        self.write_status(self.rid, state="done", shipped="abc1234")
        self.agent("done", "Result")
        self.assertIn("agent done — Result", self.watch(timeout=600)[1])
        self.assertNotIn("agent done", self.watch(timeout=600)[1])

    def test_an_end_in_the_same_millisecond_as_the_last_look_still_wakes(self):
        """An agent's time is in whole milliseconds, ours is finer: the end came out a hair before the look, and the finished work was lost."""
        self.wall0 = int(self.wall0) + 0.0009
        self.agent("working")
        self.watch(timeout=200)
        with core.edit_run(self.paths, self.rid) as r:
            r.update(state="merged", merged="abc1234")
        self.agent("done", "Result")
        self.sh.agents[0]["updatedAt"] = int(self.sh.agents[0]["updatedAt"])
        self.assertIn("agent done — Result", self.watch(timeout=600)[1])

    def test_work_that_nobody_ever_saw_running_wakes_unless_it_is_old(self):
        self.write_status(self.rid, state="done", shipped="abc1234")
        self.agent("done", "Result")
        self.sh.agents[0]["updatedAt"] -= 3600_000
        for hours, wakes in ((-1, False), (1, True)):
            with self.subTest(merged_after_last_poll=wakes):
                at = dt.datetime.fromtimestamp(self.wall0 + hours * 3600).astimezone().isoformat()
                with core.edit_run(self.paths, self.rid) as r:
                    r.update(state="merged", merged="abc1234", merged_at=at)
                core.write_json(self.paths.watch_seen, {"polled": self.wall0})
                self.assertEqual("agent done" in self.watch(timeout=600)[1], wakes)

    def test_an_idle_agent_whose_timer_never_fires_wakes_later(self):
        self.agent("working")
        self.write_status(self.rid, state="idle")
        code, err, t = self.watch(timeout=4 * 3600)
        self.assertIn("silent for", err)
        self.assertGreaterEqual(t, 3500)

    def test_silence_of_an_active_agent_still_wakes(self):
        self.agent("working")
        self.write_status(self.rid, state="active")
        self.assertIn("silent for", self.watch(timeout=3600)[1])

    def window(self, screen):
        real = self.sh.term_result
        self.sh.term_result = lambda args: {"terminal": {"tail": screen}} if args[:2] == ["terminal", "read"] else real(args)

    def test_a_window_that_closes_itself_wakes_only_if_the_agent_stays_there(self):
        self.window([*DIALOG, "", " Claude Code will automatically block", " this request in 2 minutes"])
        self.agent("waiting")
        code, err, _ = self.watch(timeout=600, at={125: lambda: self.agent("working")})
        self.assertNotIn("agent waiting", err)
        self.agent("waiting")
        code, err, t = self.watch(timeout=600)
        self.assertIn("agent waiting", err)
        self.assertGreater(t, 120)
        self.assertLess(t, 200)

    def test_an_ordinary_window_wakes_at_once(self):
        self.window(DIALOG)
        self.agent("waiting")
        code, err, t = self.watch(timeout=600)
        self.assertIn("agent waiting", err)
        self.assertLess(t, 30)

    def test_the_next_end_between_two_polls_wakes_but_a_late_event_of_the_same_turn_does_not(self):
        self.agent("done", "First")
        self.assertIn("First", self.watch()[1])
        self.clock.sleep(30)
        self.agent("done", "First")  # a helper's late event moves the time only
        self.assertIn("alive", self.watch(timeout=400)[1])
        for text in ("Second", "x" * 200, "x" * 200 + " another end"):
            self.clock.sleep(30)
            self.agent("done", text)
            self.assertIn(f"agent done — {text[:100]}", self.watch(timeout=400)[1])

    def test_a_status_or_a_memory_that_is_damaged_does_not_stop_the_watcher(self):
        self.agent("done", "Result")
        (self.paths.status / f"{self.rid}.md").write_bytes(b"state: active\nnext: \xff\n")
        for text in ("[1]", '"x"', "{", '{"states": null}', '{"states": []}', '{"sent": null, "asks": null}', '{"polled": "x", "gone": 5, "said": [], "windows": 1, "unseen": 2}',
                     json.dumps({"said": {self.rid: "x"}})):
            with self.subTest(text=text):
                self.paths.watch_seen.write_text(text)
                self.assertIn("agent done", self.watch()[1])

    def test_an_event_is_told_before_the_cleanup(self):
        import cleanup
        self.agent("done", "Result")
        with mock.patch.object(cleanup, "sweep_if_due", side_effect=KeyboardInterrupt):
            self.assertIn("agent done", self.watch()[1])

    def test_a_deleted_state_is_left_alone(self):
        self.agent("working")
        code, err, _ = self.watch(at={50: lambda: shutil.rmtree(self.paths.state)})
        self.assertEqual((code, err, self.paths.state.exists()), (0, "", False))

    def test_a_lead_that_asked_went_on_and_hung_wakes(self):
        self.agent("working")
        self.ask("active")
        self.assertIn("new question", self.watch()[1])
        self.assertIn("silent for", self.watch(timeout=9000)[1])

    def test_a_dead_holder_of_the_lock_is_waited_out(self):
        core.write_dispatcher(self.paths, "me")
        core.write_json(self.paths.watcher, {"session_id": "me", "pid": 2 ** 22 + 1})
        look = open(self.paths.state / "watch.lock", "a+")
        fcntl.flock(look, fcntl.LOCK_EX)
        lock = core.take_watch_lock(self.paths, "me", self.clock, lambda s: (self.clock.sleep(s), look.close()))
        self.assertIsNotNone(lock)
        lock.close()

    def test_a_quiet_night_does_not_wake_the_chat(self):
        """The root settings set the hook's timeout; an event of the eighth hour gets through, "I am alive" does not."""
        cfg = json.loads((td.REPO / ".claude/settings.json").read_text())
        hook = next(h for g in cfg["hooks"]["Stop"] for h in g["hooks"] if "wake.sh" in h["command"])
        self.assertTrue(hook["command"].endswith(f" {hook['timeout']}"), hook)
        self.assertGreaterEqual(hook["timeout"], 24 * 3600)
        self.agent("working")
        with mock.patch.dict("os.environ", {"UML_SILENT_MIN": "100000"}):
            code, err, t = self.watch(timeout=hook["timeout"], at={8 * 3600: lambda: self.agent("done", "Result")})
        self.assertIn("agent done — Result", err)
        self.assertNotIn("I am alive", err)
        self.assertLess(t, 8 * 3600 + 60)


if __name__ == "__main__":
    unittest.main()
