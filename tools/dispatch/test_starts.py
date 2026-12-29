"""starts.py: a start on a busy Mac waits in the queue, begins by itself, can be taken away; a failed one is told. The Mac's readings and the terminals are made up."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import starts  # noqa: E402
import test_dispatch as td  # noqa: E402
from machine import Answer, LATER  # noqa: E402

BUSY, FREE = Answer(False, [("heat", "the Mac is hot")]), Answer(True)


def tool():
    loader = importlib.machinery.SourceFileLoader("dispatch_tool", str(starts.TOOL))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("dispatch_tool", loader))
    loader.exec_module(module)
    return module


class Base(td.Base):
    def setUp(self):
        super().setUp()
        self.paths.ensure()
        self.ran = []

    def put(self, title="Storm", **kw):
        return starts.put(self.paths, ["start", "--project", "demo-a", "--title", title], "the task", "not now: hot", "demo-a", title, "lead", kw.pop("matters", []), **kw)

    def turn(self, answer=FREE, result=(0, "started demo-a-1 · lead", ""), now=None):
        def start(paths, it):
            self.ran.append(it["title"])
            self.assertEqual(starts.items(paths)[0]["state"], "starting")
            return result
        return starts.turn(self.paths, lambda waited: answer, now, start, self.sh)


class TestQueue(Base):
    def test_it_waits_while_the_mac_is_busy_and_begins_in_order_one_at_a_time(self):
        self.put("first")
        self.put("second")
        self.assertTrue(self.turn(BUSY))
        self.assertEqual((self.ran, starts.items(self.paths)[0]["why"]), ([], BUSY.line()))
        self.turn()
        self.assertEqual((self.ran, [it["title"] for it in starts.items(self.paths)]), (["first"], ["second"]))
        self.turn()
        self.assertFalse(self.turn())

    def test_the_same_start_twice_is_one_and_a_number_is_not_given_again(self):
        self.assertEqual((self.put()["n"], self.put()["again"], len(starts.items(self.paths))), (1, True, 1))
        starts.drop(self.paths, 1)
        self.assertEqual(self.put()["n"], 2)

    def test_new_options_of_the_same_start_count(self):
        self.put()
        starts.put(self.paths, ["start", "--model", "sonnet"], "the task", "busy", "demo-a", "Storm", "lead", [])
        self.assertEqual([it["argv"] for it in starts.items(self.paths)], [["start", "--model", "sonnet"]])

    def test_what_came_of_a_start_is_kept_when_the_list_is_busy(self):
        self.put()

        def start(paths, it):
            self.held = starts.lock(paths)
            self.held.__enter__()
            return 0, "started demo-a-1", ""
        try:
            starts.begin(self.paths, 1, start, self.sh)
        finally:
            self.held.__exit__(None, None, None)
        self.assertEqual(starts.items(self.paths), [])

    def test_it_can_be_taken_away_by_its_owner(self):
        self.put()
        with mock.patch.dict(os.environ, UML_ROLE="lead", UML_RUN="other-1"), self.assertRaisesRegex(core.DispatchError, "not yours"):
            starts.drop(self.paths, 1)
        self.assertIn("taken away", starts.drop(self.paths, 1))
        self.assertFalse(self.turn())
        with self.assertRaisesRegex(core.DispatchError, "no start 1"):
            starts.drop(self.paths, 1)

    def test_a_failed_start_stays_with_its_reason_and_wakes_the_dispatcher_once(self):
        self.put()
        self.turn(result=(1, "", "dispatch start: no connection"))
        self.assertFalse(self.turn(), "it is not repeated")
        self.assertIn("no connection", starts.lines(self.paths)[0])
        seen = {}
        self.assertEqual([len(starts.events(self.paths, seen, time.time())) for _ in range(2)], [1, 0])

    def test_a_mac_that_has_changed_its_mind_leaves_it_in_the_queue(self):
        self.put()
        self.turn(result=(LATER, "", ""))
        self.assertEqual(starts.items(self.paths)[0]["state"], "waits")

    def test_the_dispatcher_hears_of_one_that_waits_past_the_limit(self):
        it, seen = self.put(), {}
        self.assertEqual(starts.events(self.paths, seen, it["at"] + 1800), [])
        self.assertIn("still waits", starts.events(self.paths, seen, it["at"] + 1900)[0])

    def test_the_limit_is_counted_from_the_day_it_was_put_in(self):
        it, asked = self.put(), []
        starts.turn(self.paths, lambda waited: asked.append(waited) or BUSY, it["at"] + 500)
        self.assertEqual(asked, [500])

    def test_an_agent_is_told_and_one_that_is_gone_gets_nothing(self):
        lead = self.start()
        with mock.patch.dict(os.environ, UML_ROLE="lead", UML_RUN=lead["run_id"]):
            self.put("helper")
        self.turn()
        self.assertIn("run demo-a-1", " ".join(self.sh.term_calls(["terminal", "send"])[-1]))
        with mock.patch.dict(os.environ, UML_ROLE="lead", UML_RUN="gone-1"):
            self.put("late")
        self.turn()
        self.assertEqual(self.ran, ["helper"])
        self.assertIn("is finished", starts.items(self.paths)[0]["error"])

    def test_a_process_that_died_in_the_middle_is_not_repeated_blindly(self):
        starts.save(self.paths, {**self.put(), "state": "starting"})
        starts.serve(self.paths, sleep=lambda s: None)
        self.assertIn("dispatch status", starts.items(self.paths)[0]["error"])

    def test_one_put_in_at_the_last_moment_is_not_forgotten(self):
        self.put("first")
        done = []

        def turn(paths):
            for it in starts.waits(paths):
                (starts.folder(paths) / f"{it['n']}.json").unlink()
                done.append(it["title"])
            if len(done) == 1:
                self.put("last")  # after the look that found nothing
            return False
        starts.serve(self.paths, lambda s: None, turn)
        self.assertEqual(done, ["first", "last"])

    def test_broken_files_stop_nobody(self):
        self.put()
        (starts.folder(self.paths) / "7.json").write_text('{"n": 7}')
        (starts.folder(self.paths) / "8.json").write_text("{")
        self.assertEqual(len(starts.lines(self.paths)), 1)

    def test_a_card_of_a_queued_start_is_not_asked_about(self):
        self.put(matters=["7"])
        self.assertEqual(starts.matters(self.paths), {"7"})


class TestCommand(Base):
    """The whole way through the command itself."""

    def run_tool(self, *argv):
        out = io.StringIO()
        module = tool()
        with mock.patch.object(module.core, "Paths", lambda: self.paths), mock.patch.object(module.core, "Shell", lambda: self.sh), mock.patch.object(starts, "ensure") as self.woken, \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = module.main(list(argv))
        return code, out.getvalue()

    def test_a_busy_mac_queues_the_start_and_the_same_command_begins_it(self):
        self.sh.busy = "the Mac is hot"
        argv = ["start", "--project", "demo-a", "--title", "Storm", "--task-file", str(self.task)]
        code, said = self.run_tool(*argv)
        self.assertEqual((code, "queued: start 1" in said, self.woken.called, core.load_runs(self.paths)), (0, True, True, []))
        it = starts.items(self.paths)[0]
        self.assertEqual((it["task"], it["argv"][-2:]), (self.task.read_text(), ["--for", "none"]))
        self.assertIn("Storm", self.run_tool("queue")[1])
        self.assertEqual(self.run_tool(*it["argv"], "--task-file", str(self.task), "--queued", "1")[0], LATER)
        self.sh.busy = ""
        self.task.write_text("another text")

        def start(paths, it):
            copy = Path(self.tmp.name) / "copy.md"
            copy.write_text(it["task"])
            code, out = self.run_tool(*it["argv"], "--task-file", str(copy), "--queued", "1")
            return code, out, ""
        starts.turn(self.paths, start=start)
        run = core.load_runs(self.paths)[0]
        self.assertEqual((run["title"], starts.items(self.paths)), ("Storm", []))
        self.assertIn("storm", Path(run["brief"]).read_text())

    def test_the_start_itself_asks_by_the_clock_of_the_queue(self):
        self.sh.busy = "load 3"
        self.run_tool("start", "--project", "demo-a", "--title", "Storm", "--task-file", str(self.task))
        it = starts.items(self.paths)[0]
        starts.save(self.paths, {**it, "at": time.time() - 7200})
        self.run_tool(*it["argv"], "--task-file", str(self.task), "--queued", "1")
        self.assertGreater(self.sh.waited, 7000)
        shell = core.Shell.__new__(core.Shell)
        with mock.patch.dict(os.environ, UML_LOAD_PER_CORE="3"):
            self.assertFalse(shell.may_start(self.paths.state).go)
            shell.waited = self.sh.waited
            self.assertTrue(shell.may_start(self.paths.state).go)

    def test_a_wrong_start_is_refused_at_once_and_not_queued(self):
        self.sh.busy = "busy"
        self.assertEqual(self.run_tool("start", "--project", "nope", "--title", "x", "--task-file", str(self.task))[0], 1)
        self.assertEqual(starts.items(self.paths), [])

    def test_the_process_of_its_own_starts_it_and_leaves(self):
        fake = Path(self.tmp.name) / "tool.py"
        fake.write_text(f"import json, os, sys\njson.dump([sys.argv[1:], os.environ.get('UML_ROLE'), os.environ.get('CLAUDE_CODE_SESSION_ID')], open({str(self.tmp.name + '/ran.json')!r}, 'w'))\nprint('started demo-a-9 · x')\n")
        starts.save(self.paths, {**self.put(), "tool": str(fake)})
        real = starts.subprocess.Popen  # ensure() takes UML_ away: without the readings the process would wait for this computer to be free
        with mock.patch.dict(os.environ, CLAUDE_CODE_SESSION_ID="old", UML_ROLE="lead"), \
                mock.patch.object(starts.subprocess, "Popen", lambda *a, env, **kw: real(*a, env={**env, **td.READINGS}, **kw)):
            starts.ensure(self.paths)
        for _ in range(100):
            if not starts.items(self.paths):
                break
            time.sleep(0.1)
        argv, role, chat = json.loads(Path(self.tmp.name, "ran.json").read_text())
        self.assertEqual((argv[0], argv[-2:], role, chat, starts.items(self.paths)), ("start", ["--queued", "1"], None, None, []))


if __name__ == "__main__":
    unittest.main()
