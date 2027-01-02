"""Two computers, one dispatcher: where a start goes, what comes back, what a helper may not do. Real processes, git and connection (testdata/two.py)."""
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import assist  # noqa: E402
import dispatch_core as core  # noqa: E402
import errands  # noqa: E402
import joining  # noqa: E402
import link  # noqa: E402
import machines  # noqa: E402
import orders  # noqa: E402
import starts  # noqa: E402
import test_dispatch as td  # noqa: E402
import two  # noqa: E402

KEY = "ssh-ed25519 " + "A" * 68


class TestTogether(two.Two):
    def test_a_run_on_the_helper_from_the_start_to_the_merge(self):
        self.connect()
        run = self.begin("--on", "book")
        rid = run["run_id"]
        self.assertEqual((run["machine"], rid.endswith("-book"), self.terms(self.paths)["terminals"], len(self.terms(self.far)["terminals"])), ("book", True, [], 1))
        self.assertIn("on book", self.dispatch("status"))

        far = core.load_run(self.far, rid)
        self.status(far, needs_owner="merge: is the storm good? | go: yes", state="waiting")
        self.until(lambda: "is the storm good" in self.dispatch("inbox"), "the question has not come")
        self.dispatch("show-first", rid, "show me first")
        self.assertEqual(core.load_run(self.far, rid)["show_first"], "show me first")
        self.assertIn("is passed", self.dispatch("answer", "1", "go"))
        self.assertIn("yes", self.terms(self.far)["sent"][-1])
        self.assertTrue(core.policy.approvals(core.load_run(self.far, rid), "merge"), "the consent is where the merge asks for it")

        Path(self.far.state / "reports").mkdir(exist_ok=True)
        (self.far.state / "reports" / f"{rid}.md").write_text("the storm is ready")
        self.commit(far, {"game/storm.js": "1\n"}, "storm")
        self.status(far, state="done")
        self.assertIn("merged into main", self.dispatch("merge", rid))
        self.assertEqual(self.log("toys")[0], "storm")
        self.assertTrue((self.toys / "game/storm.js").is_file(), "the person's folder on the main computer is brought up to date too")
        self.until(lambda: (self.paths.state / "reports" / f"{rid}.md").is_file(), "the report has not come")
        self.dispatch("stop", rid)
        self.assertEqual((core.load_run(self.paths, rid)["state"], self.terms(self.far)["terminals"]), ("stopped", []))

    def test_after_an_order_the_helper_pauses_between_two_words(self):
        self.connect()
        self.begin("--on", "book")
        time.sleep(1)
        heard, end = set(), time.monotonic() + 7
        while time.monotonic() < end:
            heard.add(machines.seen(self.paths.state, "book"))
            time.sleep(0.02)
        self.assertLessEqual(len(heard), 5, "one word in three seconds")

    def test_the_folder_of_a_test_goes_only_after_what_the_helper_has_started(self):
        late = self.far.state / "late.txt"
        self.worker = two.subprocess.Popen(["/bin/sh", "-c", f"(sleep 1; echo x > '{late}') & sleep 30"])
        time.sleep(0.3)
        self.cut()
        self.assertTrue(late.is_file())

    def test_a_refusal_there_is_a_refusal_here(self):
        self.connect()
        done = self.tried("start", "--project", "game", "--title", "Storm", "--task-file", self.task, "--on", "book", "--scope", "../x")
        self.assertEqual((done.returncode, core.load_runs(self.far)), (1, []))
        self.assertIn("book:", done.stderr)

    def test_it_goes_to_the_helper_only_when_this_computer_is_busy(self):
        self.connect()
        self.assertNotIn("machine", self.begin())
        self.assertEqual(self.begin(UML_LOAD_PER_CORE="9")["machine"], "book")

    def test_both_are_busy_it_waits_and_begins_where_a_place_comes_free(self):
        self.connect(UML_LOAD_PER_CORE="9")
        self.assertIn("queued: start 1", self.dispatch("start", "--project", "game", "--title", "Storm", "--task-file", self.task, UML_LOAD_PER_CORE="9"))
        self.assertEqual((core.load_runs(self.paths), core.load_runs(self.far)), ([], []))
        self.cut()
        self.connect()
        self.until(lambda: core.load_runs(self.paths), "the queue has not begun it on the helper", 40)
        self.assertEqual(core.load_runs(self.paths)[0]["machine"], "book")

    def test_a_break_loses_nothing_and_repeats_nothing(self):
        self.connect()
        run = self.begin("--on", "book")
        self.cut()
        self.status(core.load_run(self.far, run["run_id"]), next="written while the line was down")
        self.connect()
        self.until(lambda: core.read_status(self.paths, run["run_id"]).get("next") == "written while the line was down", "the status has not come")
        self.assertEqual((len(core.load_runs(self.far)), len(self.terms(self.far)["terminals"])), (1, 1))

    def test_the_helper_decides_nothing_by_itself(self):
        for argv in (("start", "--project", "game", "--title", "x", "--task-file", self.task), ("answer", "1", "go"), ("approve", "x", "merge", "go")):
            done = self.tried(*argv, far=True)
            self.assertEqual(done.returncode, 1)
            self.assertIn("the dispatcher is on me@main", done.stderr)
        hook = self.hub2 / ".claude/hooks/dispatcher-claim.py"
        said = td.subprocess.run([sys.executable, "-B", str(hook)], input=json.dumps({"session_id": "S", "prompt": "you are the dispatcher"}), env=self.env(True), capture_output=True, text=True)
        self.assertIn("NOT the dispatcher", said.stdout)
        self.assertFalse(self.far.dispatcher.exists())


class Far(td.Base):
    """The main computer's side alone; what the helper says is made up."""

    def setUp(self):
        super().setUp()
        self.paths.ensure()
        self.now = time.time()
        core.write_json(machines.folder(self.paths.state) / "book/known.json", {})

    def run_of(self, rid="demo-1-book", **kw) -> dict:
        return {"run_id": rid, "project": "demo", "title": "Storm", "role": "lead", "state": "running", "worktree": "/there", "branch": "run/x", "terminal": "own_f1", "pane": "f1", "started": core.now_iso(), **kw}

    def hear(self, now=None, **said) -> dict:
        return link.take(self.paths, "book", {"v": machines.PROTOCOL, "at": self.now, **said}, now or self.now)


class TestTrust(Far):
    def test_it_cannot_touch_a_run_that_is_not_its_own(self):
        core.save_run(self.paths, self.run_of("mine", title="ours"))
        said = self.hear(runs=[self.run_of("mine", title="theirs")], texts={"status/mine.md": {"text": "state: done", "at": 1}, "status/../asks.md": {"text": "x", "at": 1}, "settings/demo-1-book.md": {"text": "x", "at": 1}},
                         sent={"mine": 5})
        self.assertEqual((len(said["refused"]), core.load_run(self.paths, "mine")["title"], list(self.paths.status.iterdir()), (self.paths.sent / "mine.json").exists()), (5, "ours", [], False))
        self.assertFalse((self.paths.state / "asks.md").exists())

    def test_its_paths_and_marks_become_ours(self):
        self.hear(runs=[self.run_of(status_file="/etc/x", brief="/etc/y", report="/etc/z", main_copy=True, plain={"path": "/etc"}, matters=["7"])])
        run = core.load_run(self.paths, "demo-1-book")
        self.assertEqual((run["status_file"], run["main_copy"], run["report"], "plain" in run, "matters" in run),
                         (str(self.paths.status / "demo-1-book.md"), False, str(self.paths.state / "reports/demo-1-book.md"), False, False))

    def test_what_the_main_computer_wrote_on_a_run_stays(self):
        self.hear(runs=[self.run_of()])
        with core.edit_run(self.paths, "demo-1-book") as run:
            run["matters"] = ["7"]
        self.hear(runs=[self.run_of(state="merged")])
        self.assertEqual([core.load_run(self.paths, "demo-1-book")[k] for k in ("matters", "state")], [["7"], "merged"])

    def test_nonsense_breaks_nothing(self):
        self.hear(runs=[7, {}, None], texts={"x": 1}, snap={"terminals": {"a": 1}, "agents": [1]}, can={"projects": [], "agent": 1, "programs": 5}, stirred=[1], results={"../x": {}, "1-aaaaaaaaaaaa": 5})
        self.assertEqual(core.load_runs(self.paths), [])
        machines.lines(self.paths)
        with self.assertRaises(link.Wrong):
            link.take(self.paths, "book", {"v": 99}, self.now)


class TestOrders(Far):
    def give(self, what="send", **kw):
        """One order; what the other side does while we wait is `there`."""
        there, clock = kw.pop("there", lambda: None), iter(range(0, 10_000, 5))
        return orders.do(self.paths, "book", what, {"run": "r"}, clock=lambda: float(next(clock)), sleep=lambda s: there())

    def test_not_connected_is_said_at_once_and_nothing_is_left_lying(self):
        with self.assertRaisesRegex(core.DispatchError, "not connected.*nothing was done"):
            self.give()
        self.assertFalse(orders.folder(self.paths.state, "book").exists())

    def test_an_order_nobody_took_is_taken_back(self):
        self.hear()
        with self.assertRaisesRegex(core.DispatchError, "taken back"):
            self.give()
        self.assertEqual(self.hear()["orders"], [])

    def test_an_abandoned_order_is_not_handed_over_later(self):
        core.write_json(orders.folder(self.paths.state, "book") / "1-aaaaaaaaaaaa.json", {"id": "1-aaaaaaaaaaaa", "what": "start", "args": {}, "state": "new", "at": self.now - 3600})
        self.assertEqual(self.hear()["orders"], [])

    def test_the_same_order_twice_is_done_once_and_an_old_one_never(self):
        far, begun = core.Paths(state=self.paths.state.parent / "far", hub=self.hub), []
        o = {"id": "1-aaaaaaaaaaaa", "what": "send", "args": {"run": "r"}, "age": 1}
        for _ in range(2):
            errands.take_orders(far, [o, {**o, "id": "2-aaaaaaaaaaaa", "age": 900}], self.now)
            errands.work_off(far, {}, self.now, lambda path: begun.append(path.stem))
        self.assertEqual(begun, ["1-aaaaaaaaaaaa"])
        done = {o["id"]: o["result"]["error"] for o in errands.ledger(far.state) if o["state"] == "done"}
        self.assertIn("too late", done["2-aaaaaaaaaaaa"])
        self.assertIn("broke off", done["1-aaaaaaaaaaaa"], "its process is gone and it said nothing: told, not repeated")

    def test_two_orders_about_one_run_go_one_after_another_and_a_merge_holds_nothing_up(self):
        far, begun = core.Paths(state=self.paths.state.parent / "far", hub=self.hub), []
        alive = mock.Mock(poll=lambda: None)
        errands.take_orders(far, [{"id": f"{n}-aaaaaaaaaaaa", "what": what, "args": {"run": "r"}, "age": 0} for n, what in enumerate(("merge", "send", "send"), 1)], self.now)
        errands.work_off(far, {}, self.now, lambda path: begun.append(path.stem[0]) or alive)
        self.assertEqual(begun, ["1", "2"])


class TestWatch(Far):
    def test_a_silent_helper_with_work_is_told_once_and_its_agents_are_not_called_silent(self):
        self.hear(runs=[self.run_of()], snap={"terminals": {"own_f1": {"handle": "own_f1", "paneKey": "f1"}}, "agents": [{"paneKey": "f1", "state": "working", "updatedAt": self.now * 1000}]})
        seen, nudged = {}, []
        look = lambda at: core.detect_events(self.paths, core.snapshot(self.sh, self.paths), seen, self.now + at, nudge=lambda *a: nudged.append(a))  # noqa: E731
        self.assertEqual(look(10), [])
        told = look(4000)
        self.assertEqual((len(told), "book has been silent" in told[0], look(4020), nudged), (1, True, [], []))

    def test_why_an_agent_there_waits_is_known_here(self):
        self.hear(runs=[self.run_of()], snap={"terminals": {}, "agents": [], "screens": {"demo-1-book": {"status": "running", "tail": ["Allow this command?", "1. Yes"]}}})
        self.assertEqual(core.screen_reason(self.sh, core.load_run(self.paths, "demo-1-book"), self.paths), "Allow this command?")


class TestWhere(Far):
    WANT = {"project": "game", "role": "lead", "base": "main", "agent": "claude", "heavy": False, "by_agent": False}

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(core.repos, "home", lambda hub, name: object() if name == "game" else None)
        patch.start()
        self.addCleanup(patch.stop)

    def can(self, **kw) -> None:
        self.hear(can={"agent": {"go": True}, "heavy": {"go": True}, "holder": "", "programs": ["claude"], "projects": {"game": "", "new": "not trusted"}, **kw})

    def where(self, on=None, here=False, **want):
        return machines.choose(self.paths, {**self.WANT, **want}, on, here, self.now)

    def test_ours_is_first_and_without_a_free_helper_it_stays(self):
        self.can()
        self.assertEqual((self.where(here=True), self.where(), self.where("here")), (None, "book", None))
        self.can(agent={"go": False, "line": "hot"})
        self.assertIsNone(self.where())

    def test_what_only_this_computer_has_never_goes_away(self):
        self.can()
        self.assertEqual([self.where(**w) for w in ({"role": "worker"}, {"base": "run/x"}, {"project": "folder"}, {"by_agent": True}, {"agent": "codex"})], [None] * 5)

    def test_a_named_helper_that_is_busy_is_waited_for_and_one_that_cannot_is_refused(self):
        self.can(agent={"go": False, "line": "hot"})
        with self.assertRaises(core.NotNow):
            self.where("book")
        for on, want in (("nobody", {}), ("book", {"project": "new"}), ("book", {"project": "folder"})):
            with self.assertRaises(core.DispatchError) as e:
                self.where(on, **want)
            self.assertNotIsInstance(e.exception, core.NotNow)

    def test_heavy_work_goes_where_the_heavy_place_is_free(self):
        self.can(holder="a render")
        self.assertEqual((self.where(heavy=True), self.where()), (None, "book"))

    def test_a_start_that_waits_for_the_helper_does_not_hold_the_others(self):
        self.can(agent={"go": False, "line": "hot"})
        for title, more in (("render", ["--on", "book"]), ("other", [])):
            starts.put(self.paths, ["start", "--project", "game", "--title", title, *more], title, "busy", "game", title, "lead", [])
        begun = []
        with mock.patch.object(starts, "begin", lambda paths, n, *a: begun.append(n)):
            starts.turn(self.paths)
        self.assertEqual(begun, [2])


class TestJoin(td.Base):
    def setUp(self):
        super().setUp()
        self.paths.ensure()
        self.key = Path(self.tmp.name) / "key"
        self.key.write_text(KEY + " somebody@somewhere\n")
        patch = mock.patch.object(assist, "ensure")
        patch.start()
        self.addCleanup(patch.stop)

    def join(self):
        return joining.join(self.paths, "book", ["me@10.0.0.2"], str(self.key), self.sh)

    def test_the_key_opens_only_the_connection_and_names_nobody(self):
        line = next(x for x in joining.add(self.paths, "book", str(self.key)) if x.startswith("restrict"))
        self.assertRegex(line, r'^restrict,command="[^"]+link\.py\' book" ssh-ed25519 A+$')
        self.key.write_text("-----BEGIN " + "OPENSSH PRIVATE KEY-----\n")
        with self.assertRaisesRegex(core.DispatchError, "not one public ssh key"):
            joining.add(self.paths, "book", str(self.key))

    def test_joining_releases_the_dispatcher_and_leaving_gives_it_back(self):
        core.write_dispatcher(self.paths, "S")
        self.join()
        since = machines.helper(self.paths.state)["since"]
        self.assertFalse(self.paths.dispatcher.exists())
        self.assertIn("NOT the dispatcher", machines.why_no_dispatcher(self.paths.state))
        joining.leave(self.paths)
        self.assertEqual(machines.why_no_dispatcher(self.paths.state), "")
        self.join()
        self.assertEqual(machines.helper(self.paths.state)["since"], since, "runs of the time before are still told")

    def test_not_while_its_own_agents_work(self):
        self.start()
        with self.assertRaisesRegex(core.DispatchError, "not finished"):
            self.join()

    def test_an_address_is_not_an_option_of_ssh(self):
        with self.assertRaisesRegex(core.DispatchError, "<user>@<address>"):
            joining.join(self.paths, "book", ["-oProxyCommand=x"], str(self.key), self.sh)


if __name__ == "__main__":
    unittest.main()
