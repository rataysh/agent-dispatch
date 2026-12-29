"""A problem says what became of its protection; the open ones are in the backlog; an ordinary folder does not hide work nobody accepted."""
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import backlog  # noqa: E402
import dispatch_core as core  # noqa: E402
import foreign  # noqa: E402
import helpers  # noqa: E402
import installed  # noqa: E402
import problems  # noqa: E402

NAME = "work/problems/2026-12-25-lead-x.md"


def record(state="", **more):
    return "# The recorder hung\n\nLost: 20 minutes.\n**Protection:** an exit.\n" + (f"protection_state: {state}\n" if state else "") + "".join(f"{k}: {v}\n" for k, v in more.items())


class TestLine(unittest.TestCase):
    def test_forms(self):
        there = {"tools/test_a.py", "docs"}.__contains__
        for state, why in (("", "no line"), ("later", "no line"), ("done", "by which"), ("done tools/no.py", "no such file"), ("done /etc/hosts", "no such file"), ("done ../a", "no such file"), ("impossible", "and why"),
                           ("open", None), ("open · a guard is needed", None), ("impossible — code cannot tell taste", None), ("done `tools/test_a.py::test_x`", None), ("done tools/test_a.py, the last test", None)):
            got = problems.wrong(record(state), there)
            self.assertTrue(got is None if why is None else got and why in got, (state, got))
        self.assertIsNone(problems.wrong("**protection_state:** open", there))

    def test_a_report(self):
        self.assertIsNone(problems.of_report("# Report\n", lambda _: False))
        two = record("open") + record()
        self.assertIn("no line", problems.of_report(two, lambda _: False))
        self.assertIsNone(problems.of_report(record("open") + record("impossible taste"), lambda _: False))


class TestMerge(foreign.World):
    def test_a_branch_with_an_unfinished_record_is_refused(self):
        run = self.start()
        for state, why in (("", "no line"), ("done game/no.js", "no such file")):
            self.commit(run, {NAME: record(state)})
            with self.assertRaisesRegex(core.DispatchError, why):
                core.cmd_merge(self.sh, self.paths, run["run_id"])
        self.commit(run, {NAME: record("done game/ok.txt")})
        core.cmd_merge(self.sh, self.paths, run["run_id"])

    def test_old_records_are_not_a_debt_of_a_new_branch(self):
        self.push(self.toys, "old", {NAME: record()})
        run = self.start()
        self.commit(run, {"game/a.js": "1\n"})
        core.cmd_merge(self.sh, self.paths, run["run_id"])

    def test_open_ones_are_in_the_backlog(self):
        self.push(self.toys, "p", {NAME: record("open"), "work/problems/2026-12-20-lead-y.md": record("open", project="game", repeated="2026-12-24").replace("recorder", "server"),
                                   "work/problems/2026-12-21-lead-z.md": record("done game/ok.txt"), "work/problems/2026-12-22-lead-o.md": record()})
        (self.paths.state / "problems").mkdir(parents=True)
        (self.paths.state / "problems/2026-12-25-lead-q.md").write_text(record("open", project="old"))
        os.environ["UML_STATE"] = str(self.paths.state)
        said = "\n".join(backlog.summary(self.sh, self.hub))
        game = said.split("## game")[1].split("\n\n")[0]
        self.assertIn("Problems without a protection: 2", game)
        self.assertLess(game.index("The server hung · came back 1 time, last 2026-12-24"), game.index("The recorder hung"))
        self.assertIn("Problems without a protection: 1", said.split("## old")[1])

    def test_a_researcher_ends_only_with_a_state(self):
        report, status = self.root / "r.md", self.root / "s.md"
        status.write_text("state: done\nnext: none\nnothing_to_ship: report\n")
        env = {**os.environ, "UML_ROLE": "research", "UML_REPORT": str(report), "UML_STATUS": str(status), "UML_RUN": "r", "UML_STATE": str(self.paths.state), "UML_HUB": str(self.hub)}
        for state, blocked in (("", True), ("open", False)):
            report.write_text(record(state))
            p = subprocess.run([sys.executable, "-B", f"{self.hub}/.claude/hooks/status-gate.py"], env=env, input=json.dumps({"hook_event_name": "Stop", "session_id": "S"}), capture_output=True, text=True)
            self.assertEqual("protection_state" in p.stdout, blocked, p.stdout + p.stderr)


class TestFolder(installed.Installed):
    def setUp(self):
        super().setUp()
        self.notes = self.folder()
        self.connect(self.notes, checks="test -f a.txt")

    def test_a_record_of_this_run_and_of_another_one(self):
        run = self.start("notes")
        self.status(run, state="done", nothing_to_ship="in the folder")
        at = self.paths.state / "problems"
        at.mkdir(exist_ok=True)
        (at / "2026-12-01-lead-old.md").write_text(record())
        os.utime(at / "2026-12-01-lead-old.md", (time.time() - 9999,) * 2)
        (at / "2026-12-25-lead-theirs.md").write_text(record(project="other"))
        mine = at / "2026-12-25-lead-mine.md"
        mine.write_text(record(project="notes"))
        with self.assertRaisesRegex(core.DispatchError, "no line"):
            core.cmd_merge(self.sh, self.paths, run["run_id"])
        mine.write_text(record("done a.txt", project="notes"))
        (at / "2026-12-25-lead-whose.md").write_text(record("open"))  # maybe of an agent at work elsewhere: named, not refused
        self.assertIn("2026-12-25-lead-whose.md", core.cmd_merge(self.sh, self.paths, run["run_id"]))

    def test_stop_and_the_next_start_name_what_nobody_accepted(self):
        run = self.start("notes")
        (self.notes / "half.txt").write_text("x")
        said = core.cmd_stop(self.sh, self.paths, run["run_id"])
        self.assertIn("NOT ACCEPTED", said)
        self.assertIn("half.txt", said)
        self.sh.terminals = []
        idle = self.start("notes")  # it was told and did nothing about it
        core.cmd_stop(self.sh, self.paths, idle["run_id"])
        self.sh.terminals = []
        second = self.start("notes")
        brief = Path(second["brief"]).read_text()
        self.assertIn(run["run_id"], brief)
        self.assertIn("half.txt", brief)
        self.status(second, state="done", nothing_to_ship="in the folder")
        core.cmd_merge(self.sh, self.paths, second["run_id"])
        self.assertNotIn("NOT ACCEPTED", core.cmd_stop(self.sh, self.paths, second["run_id"]))
        self.assertNotIn("Unaccepted", Path(self.start("notes")["brief"]).read_text())


class TestHelpers(foreign.World):
    def test_the_line_in_the_report(self):
        def answer(id_, new, out):
            return json.dumps({"message": {"id": id_, "usage": {"input_tokens": new, "cache_read_input_tokens": 1000, "output_tokens": out}}}) + "\n"
        chat = self.root / "c.jsonl"
        chat.write_text(answer("a", 1000, 0))
        self.assertEqual(helpers.line(str(chat)), "")
        foreign.write(self.root, {"c/subagents/agent-1.jsonl": answer("b", 2000, 10) + answer("b", 2000, 1000) + "broken\n"})
        self.assertEqual(helpers.line(str(chat)), "Helpers: 1 · tokens: new 2k, reread 1k, output 1k · 75% of the whole chat's new and output")
        self.assertEqual(helpers.line(None), "")


if __name__ == "__main__":
    unittest.main()
