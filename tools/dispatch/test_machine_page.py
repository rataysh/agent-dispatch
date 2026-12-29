"""The page's and the status's line about the computer: load, heat, what heavy work runs, who waits for what. The readings are made up."""
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import heat  # noqa: E402
import heavy  # noqa: E402
import machine  # noqa: E402
import page_artifact  # noqa: E402
from test_live_page import PageBase  # noqa: E402


class TestPage(PageBase):
    def look(self, level, ago=0):
        with mock.patch.object(heat, "MAC", True):
            heat.look(self.paths.state, time.time() - ago, lambda: level, lambda state: [])

    def wait(self, **it):
        (self.paths.state / "heavy/waits").mkdir(parents=True, exist_ok=True)
        (self.paths.state / f"heavy/waits/{os.getpid()}.json").write_text(json.dumps({"why": "heat", "since": time.time(), "until": time.time() + 60, "seen": time.time(), **it}))

    def test_the_line_is_always_there(self):
        self.look(0)
        it = self.view()["machine"]
        self.assertEqual(it, {"load": "light", "heat": "normal", "loud": False, "running": [], "waits": [], "queue": []})
        os.environ["UML_LOAD_PER_CORE"] = "1.5"
        self.assertEqual(self.view()["machine"]["load"], "busy")

    def test_what_runs_and_waits_is_named_by_the_title_of_its_task(self):
        self.look(1)
        title = core.load_runs(self.paths)[0]["title"]
        self.wait(what="blend.py", run=self.rid)
        self.assertEqual([(w["title"], w["why"]) for w in self.view()["machine"]["waits"]], [(title, "heat")])
        self.assertIn(self.rid, core.cmd_status(self.sh, self.paths)[-1])
        self.wait(what="a render by hand", run="")
        heavy.claim(self.paths.state, "x", self.rid, os.getpid(), time.time())
        it = self.view()["machine"]
        self.assertEqual(([w["title"] for w in it["waits"]], [w["title"] for w in it["running"]], it["heat"]), (["a render by hand"], [title], "warm"))

    def test_every_word_of_the_line_has_its_label(self):
        labels = self.view()["labels"]
        for name in [f"load_{x}" for x in ("light", "busy", "full")] + [f"heat_{x}" for x in (*heat.NAMES, "cooling", "unknown")] + [f"waits_{x}" for x in ("heat", "load", "disk", "turn", "pause")]:
            self.assertIn(name, labels)

    def test_broken_numbers_do_not_break_the_line(self):
        self.look(1)
        path = self.paths.state / "heat/now.json"
        path.write_text(path.read_text().replace('"stage": 1', '"stage": 1e999'))
        self.wait(what="x", run="", until=float("inf"))
        self.assertIn("waits", core.cmd_status(self.sh, self.paths)[-1])

    def test_critical_is_loud_and_wakes_the_dispatcher_once(self):
        self.look(3)
        self.assertTrue(self.view()["machine"]["loud"])
        seen, now = {}, time.time()
        self.assertEqual([len(machine.events(self.paths.state, seen, now)) for _ in range(2)], [1, 0])
        self.look(1)
        self.look(3)
        self.assertEqual(machine.events(self.paths.state, seen, now), [], "to and fro is the same heat")

    def test_no_answer_and_no_look_are_told_apart(self):
        self.look(None)
        self.assertEqual(self.view()["machine"]["heat"], "unknown")
        self.assertIn("not known", core.cmd_status(self.sh, self.paths)[-1])
        (self.paths.state / "heat/now.json").unlink()
        self.look(1, ago=heat.GAP + 5)
        self.assertEqual(self.view()["machine"]["heat"], "")

    def test_the_copy_on_claude_ai_is_behind_when_somebody_waits_not_when_the_load_changes(self):
        self.look(0)
        before = page_artifact.print_of(self.view())
        os.environ["UML_LOAD_PER_CORE"] = "1.5"
        self.assertEqual(page_artifact.print_of(self.view()), before)
        self.wait(what="x", run="")
        self.assertNotEqual(page_artifact.print_of(self.view()), before)


if __name__ == "__main__":
    unittest.main()
