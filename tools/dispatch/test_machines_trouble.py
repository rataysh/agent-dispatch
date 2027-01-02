"""Two computers when something goes wrong: news that comes late, a damaged or foreign word, a sleeping laptop, a helper that is gone for good."""
import datetime as dt
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import assist  # noqa: E402
import cards  # noqa: E402
import dispatch_core as core  # noqa: E402
import errands  # noqa: E402
import helper_word  # noqa: E402
import joining  # noqa: E402
import machines  # noqa: E402
import orders  # noqa: E402
import test_machines as tm  # noqa: E402
import two  # noqa: E402

real = core.write_json
RUN, ASKS = "demo-1-book", "state: waiting\nneeds_owner: which colour? | go: red\n"


def iso(at: float) -> str:
    return dt.datetime.fromtimestamp(at).astimezone().isoformat()


class TestNews(tm.Far):
    def snap(self, state="working", at=0.0, pane="f1") -> dict:
        return {"terminals": {"own_f1": {"handle": "own_f1", "paneKey": pane}}, "agents": [{"paneKey": pane, "state": state, "updatedAt": (self.now + at) * 1000}]}

    def look(self, seen: dict, at: float) -> list[str]:
        return core.detect_events(self.paths, core.snapshot(self.sh, self.paths), seen, self.now + at)

    def test_an_end_that_is_heard_after_the_look_is_told_once(self):
        seen, began = {}, iso(self.now - 100)
        self.hear(runs=[self.run_of(started=began)], texts={f"status/{RUN}.md": {"text": "state: active\nneeds_owner: none\n", "at": self.now - 50}}, snap=self.snap(at=-5))
        self.look(seen, 0)
        self.look(seen, 20)  # it ended at 18, the word is still on its way
        self.hear(self.now + 21, runs=[self.run_of(started=began, state="merged", merged="a", merged_at=iso(self.now + 17))], texts={f"status/{RUN}.md": {"text": "state: done\nneeds_owner: none\n", "at": self.now + 17}}, snap=self.snap("done", 18))
        self.assertEqual([len(self.look(seen, at)) for at in (22, 40, 60)], [1, 0, 0])

    def test_a_damaged_field_is_refused_and_every_command_goes_on(self):
        for bad in ({"started": 5}, {"started": "x"}, {"merged_at": []}, {"repo": "x"}, {"scope_paths": [1]}, {"approvals": ["x"]}):
            with self.subTest(bad):
                self.assertEqual(len(self.hear(runs=[self.run_of(**bad)])["refused"]), 1)
        self.assertEqual(core.load_runs(self.paths), [])
        self.hear(runs=[self.run_of()])
        for at in ("x", float("nan"), {}):
            snap = self.snap()
            snap["agents"][0]["updatedAt"] = at
            self.hear(snap=snap, stirred={RUN: at}, sent={RUN: at}, texts={f"status/{RUN}.md": {"text": "", "at": at}})
            self.look({}, 1)

    def test_it_does_not_speak_for_a_run_of_ours(self):
        core.save_run(self.paths, self.run_of("mine", terminal="own_m", pane="m"))
        self.sh.terminals = [{"handle": "own_m", "paneKey": "m"}]
        self.hear(runs=[self.run_of(pane="m")], snap=self.snap("done", pane="m"))
        self.assertEqual(core.snapshot(self.sh, self.paths)["agents"], [])

    def test_every_merge_is_brought_home_and_a_silent_server_is_asked_again(self):
        codes, asked = [0, 1, 1, 0], []
        sh = mock.Mock(git=lambda *a, **k: asked.append(a) or (codes[len(asked) - 1], "", "no network"))
        with mock.patch.object(core.repos, "home", lambda *a: mock.Mock(clone=self.paths.state, main="main")), mock.patch.object(core, "update_local_main", lambda *a: ""):
            said = []
            for sha, at in (("a", 0), ("a", 5), ("b", 10), ("b", 20), ("b", 700), ("b", 1400), ("b", 3000)):
                self.hear(runs=[self.run_of(state="merged", merged=sha, repo={"name": "x"})])
                said.append(len(machines.bring_home(sh, self.paths, self.now + at)))
        self.assertEqual((len(asked), said), (4, [0, 0, 1, 0, 0, 0, 0]))


class TestGone(tm.Far):
    def far(self) -> core.Paths:
        paths = core.Paths(state=self.paths.state.parent / "far", hub=self.hub)
        paths.ensure()
        return paths

    def asked(self) -> None:
        self.hear(runs=[self.run_of()], texts={f"status/{RUN}.md": {"text": ASKS, "at": self.now}})
        core.sync_asks(self.paths)

    def test_an_order_that_stood_too_long_does_not_begin(self):
        far, begun, first = self.far(), [], mock.Mock(poll=lambda: None)
        errands.take_orders(far, [{"id": f"{n}-aaaaaaaaaaaa", "what": "start", "args": {}, "age": 0} for n in (1, 2, 3)], self.now)
        own, begin = {}, lambda path: begun.append(path.stem[0]) or first
        errands.work_off(far, own, self.now, begin)
        first.poll = lambda: 0
        errands.work_off(far, own, self.now + 100, begin)
        errands.work_off(far, own, self.now + 6 * 3600, begin)
        self.assertEqual(begun, ["1", "2"])
        self.assertIn("too late", errands.ledger(far.state)[2]["result"]["error"])

    def test_an_order_that_has_ended_is_forgotten(self):
        """Its process stayed in the list for ever, and the helper, which looks for an ended one, never paused again."""
        far, child = self.far(), mock.Mock(poll=lambda: None)
        errands.take_orders(far, [{"id": "1-aaaaaaaaaaaa", "what": "start", "args": {}, "age": 0}], self.now)
        own, path = {}, errands.book(far.state) / "1-aaaaaaaaaaaa.json"
        errands.work_off(far, own, self.now, lambda path: child)
        core.write_json(path, {**core.read_json(path, None), "state": "done", "result": {"ok": True}})
        errands.work_off(far, own, self.now, None)
        self.assertEqual(list(own), ["1-aaaaaaaaaaaa"], "it still runs: its end is waited for")
        child.poll = lambda: 0
        errands.work_off(far, own, self.now, None)
        self.assertEqual(own, {})

    def test_the_record_of_the_connection_is_written_only_when_it_says_something_new(self):
        at, written = self.far().state / "assist/now.json", []
        with mock.patch.object(core, "write_json", side_effect=lambda path, data: written.append(data) or real(path, data)):
            for second in range(0, 60, 3):
                helper_word.note(at, heard=self.now + second, trouble="", refused=[])
            self.assertLessEqual(len(written), 5)
            self.assertLess(self.now + 57 - core.read_json(at, None)["heard"], machines.QUIET, "a living connection is never called lost")
            helper_word.note(at, trouble="no answer")
            self.assertEqual(core.read_json(at, None)["trouble"], "no answer")

    def test_leaving_takes_back_what_has_not_begun(self):
        far = self.far()
        core.write_json(far.state / "helper.json", {"name": "book", "to": ["me@main"], "key": "k", "since": 1})
        errands.take_orders(far, [{"id": "1-aaaaaaaaaaaa", "what": "start", "args": {}, "age": 0}], self.now)
        joining.leave(far)
        self.assertEqual(errands.ledger(far.state)[0]["state"], "done")

    def test_the_questions_of_a_removed_computer_are_closed_and_its_run_can_be_rejected(self):
        self.asked()
        joining.remove(self.paths, "book", True)
        self.assertEqual([it["status"] for it in core.sync_asks(self.paths)[0]["items"]], ["answered"])
        core.cmd_reject(self.paths, RUN, "no")
        self.assertEqual(core.load_run(self.paths, RUN)["rejected"]["words"], "no")

    def test_an_answer_here_lets_the_copy_there_go(self):
        self.asked()
        self.assertEqual(self.hear()["answered"], [])
        data = core.load_asks(self.paths)
        data["items"][0].update(status="answered", answer="red")
        core.write_json(self.paths.asks, data)
        far, said = self.far(), self.hear()["answered"]
        for _ in range(2):
            errands.take_answers(far, said)
        items = core.load_asks(far)["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(cards.run_waits({"run_id": RUN, "state": "stopped"}, {"needs_owner": "which colour? | go: red", "state": "waiting"}, items), "")

    def test_a_start_chosen_for_a_sleeping_helper_waits_and_a_named_one_is_refused(self):
        with self.assertRaises(core.NotNow):
            orders.start(self.paths, "book", {}, named=False)
        with self.assertRaises(core.DispatchError) as e:
            orders.start(self.paths, "book", {})
        self.assertNotIsInstance(e.exception, core.NotNow)

    def test_a_cleanup_that_cannot_finish_is_not_begun_at_every_word(self):
        begun, sweeper = [], []
        with mock.patch.object(assist.subprocess, "Popen", lambda *a, **k: begun.append(1) or mock.Mock(poll=lambda: 0)):
            for _ in range(5):
                assist.upkeep(self.paths, sweeper)
        self.assertEqual(len(begun), 1)


class TestJoinedAnew(two.Two):
    def test_the_connection_goes_on_with_the_new_settings(self):
        self.connect()
        with mock.patch.dict(os.environ, self.env(True)):
            core.write_json(self.far.state / "helper.json", {**machines.helper(self.far.state), "to": ["me@main", "me@other"], "joined": "again"})
            assist.ensure(self.far)
            at = time.time() + 5
            self.until(lambda: machines.seen(self.paths.state, "book") > at, "it has not gone on")
        (self.far.state / "helper.json").unlink()
        self.until(lambda: not assist.running(self.far.state), "it has not left")


if __name__ == "__main__":
    unittest.main()
