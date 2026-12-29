"""Switched off: from the answer of `off` on, no agent is started and nothing is written into a terminal."""
import os
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import connect  # noqa: E402
import dispatch_core as core  # noqa: E402
import installed  # noqa: E402
import switch  # noqa: E402


class TestSwitch(installed.Installed):
    def setUp(self):
        super().setUp()
        self.off = self.paths.state / "off"
        self.connect(self.toys / "game", checks="none")

    def sent(self) -> list:
        return self.sh.term_calls(["terminal", "send"])

    def created(self) -> list:
        return self.sh.term_calls(["terminal", "create"])

    def test_nothing_is_sent_to_an_open_agent(self):
        run = self.start()
        self.status(run, needs_owner="publish the game · yes or no · yes")
        core.cmd_inbox(self.paths)
        self.off.write_text("")
        for call in (lambda: core.cmd_send(self.sh, self.paths, run["run_id"], "hello"), lambda: core.cmd_answer(self.sh, self.paths, 1, "go"),
                     lambda: core.cmd_approve(self.paths, run["run_id"], "merge", "go"), lambda: core.cmd_merge(self.sh, self.paths, run["run_id"], approved="go")):
            with self.assertRaisesRegex(core.DispatchError, "switched off"):
                call()
        self.assertEqual(self.sent(), [])
        self.assertEqual(core.load_asks(self.paths)["items"][0]["status"], "open")
        self.assertNotIn("approvals", core.load_run(self.paths, run["run_id"]))
        self.off.unlink()
        core.cmd_answer(self.sh, self.paths, 1, "go")
        self.assertEqual(len(self.sent()), 1, "on again, the same question is answered")

    def test_off_during_the_build_starts_nothing(self):
        self.sh.term_bin = None
        with mock.patch.object(core.terminals, "ready", lambda *a: self.off.write_text("")), self.assertRaisesRegex(core.DispatchError, "switched off"):
            self.start()
        self.assertEqual((self.created(), core.load_runs(self.paths)), ([], []))

    def test_off_while_the_copy_is_made_starts_nothing(self):
        notes = self.folder()
        self.connect(notes, checks="none")
        real = core.build_brief
        for project in ("game", "notes"):
            with mock.patch.object(core, "build_brief", lambda *a: (self.off.write_text(""), real(*a))[1]), self.assertRaisesRegex(core.DispatchError, "switched off"):
                self.start(project)
            self.off.unlink()
        self.assertEqual(self.created(), [])
        self.assertEqual({r["state"] for r in core.load_runs(self.paths)}, {"failed"})

    def test_off_waits_for_a_start_that_has_begun_and_names_it(self):
        begun, go, said = threading.Event(), threading.Event(), []
        term = self.sh.term

        def slow(*args, **kw):
            if args[:2] == ("terminal", "create"):
                begun.set()
                go.wait(20)
            return term(*args, **kw)
        self.sh.terminals = [{"handle": "own_1", "paneKey": "tab1:leaf1"}]
        with mock.patch.object(self.sh, "term", slow):
            start = threading.Thread(target=self.start)
            start.start()
            self.assertTrue(begun.wait(60))
            off = threading.Thread(target=lambda: said.extend(switch.command(self.sh, self.paths, False)))
            off.start()
            off.join(1)
            self.assertTrue(off.is_alive() and self.off.exists(), "the mark is there at once, the answer waits")
            go.set()
            start.join(20)
            off.join(20)
        run, = core.load_runs(self.paths)
        self.assertRegex("\n".join(said), f"Agents still open: {run['run_id']}")

    def test_codex_question_is_not_answered_after_off(self):
        run = {"terminal": "own_1", "cwd": "/x"}
        self.off.write_text("")
        with mock.patch.object(core, "asks_trust", lambda *a: True):
            self.assertFalse(core.open_restricted(self.sh, self.paths, run, wait=3, sleep=lambda s: None))
        self.assertEqual(self.sent(), [])

    def test_off_while_connecting_writes_nothing(self):
        notes, was = self.folder(), (self.mine / "repos.json").read_text()
        with mock.patch.object(connect.trust, "missing", lambda *a: self.off.write_text("") and ""), self.assertRaisesRegex(connect.Refused, "switched off"):
            self.connect(notes, checks="none")
        self.assertEqual((self.mine / "repos.json").read_text(), was)
        self.assertFalse((self.mine / "projects/notes").exists())

    def test_every_command_knows_whether_it_works_while_off(self):
        self.off.write_text("")
        words = {"start": ("--project", "game", "--title", "t", "--task-file", self.task), "send": ("x", "hello"), "answer": ("1", "go"), "approve": ("x", "merge", "go"),
                 "merge": ("x",), "request": ("do it",), "connect": (self.toys,),
                 "page": (), "note": ("1", "--title", "t"), "next": ("a step",), "scope": ("x", "--add", "kit", "why")}
        for name, more in words.items():
            p = self.dispatch(name, *more)
            self.assertEqual((p.returncode, "switched off" in p.stderr), (1, True), (name, p.stderr))
        self.assertFalse((self.paths.state / "requests.json").exists())
        for name in ("status", "inbox", "recover", "backlog", "close"):
            self.assertNotIn("switched off", self.dispatch(name, *(("1", "done") if name == "close" else ())).stderr, name)
        self.assertNotIn("switched off", self.dispatch("stop", "nobody").stderr)
        p = self.dispatch("--help")
        known = set(p.stdout.partition("{")[2].partition("}")[0].split(","))
        self.assertEqual(known, {*switch.WHILE_OFF, *words}, "a new command: decide whether it works while off")


if __name__ == "__main__":
    unittest.main()
