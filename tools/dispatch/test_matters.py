"""A matter some run already does is not "waiting for you", and a card there names a step of the person."""
import json
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import live_page  # noqa: E402
import matters  # noqa: E402
import page_card  # noqa: E402
import page_words  # noqa: E402
import speech  # noqa: E402
from test_live_page import PageBase  # noqa: E402

LOOK = "how to print the recipe book \u00b7 print shop / at home \u00b7 print shop"
WORDS = {"title": "The recipe book on paper", "why": "Now it is only a file", "about": "A yes: an agent prepares it. A no: it stays a file"}
CARD = "Now nothing from you. The agent finishes the layout and writes the steps, then you take it to the print shop."
GERMAN = {"idle": ["\\bnichts zu tun\\b"], "idle_besides": ["\\bsonst\\b"], "idle_branch": ["\\bwenn\\b"]}  # a language a workshop has added


class MatterBase(PageBase):
    def setUp(self):
        super().setUp()
        self.ask(LOOK)
        page_words.note(self.paths, "1", **WORDS)
        self.second = self.other()

    def other(self, state="running", status="active", needs="none", project="demo-a"):
        rid = f"{project}-0101-00000{len(core.load_runs(self.paths))}"
        core.save_run(self.paths, {**core.load_run(self.paths, self.rid), "run_id": rid, "project": project, "title": "Prepare the book", "state": state})
        self.write_status(rid, state=status, needs_owner=needs)
        return rid

    def page(self):
        got = self.view()
        return [it["id"] for it in got["waiting"]], {w["id"]: [(m["id"], m["title"]) for m in w["matters"]] for w in got["working"]}


class TestInWork(MatterBase):
    def test_a_started_matter_leaves_what_waits_and_stands_with_its_run(self):
        self.assertEqual(self.page()[0], ["1"])
        said = matters.take(self.paths, self.second, matters.chosen(self.paths, "demo-a", ["1"]))
        self.assertIn("dispatch answer 1", said[0], "the number is open still: the dispatcher is told to record the words")
        waits, works = self.page()
        self.assertEqual((waits, works[self.second]), ([], [("1", WORDS["title"])]))
        self.assertEqual(core.cmd_inbox(self.paths), ["Nothing is waiting for you.", f"In progress already, not waiting: 1 \u2014 {self.second}"])

    def test_an_open_question_comes_back_when_the_run_is_over_and_an_answered_one_does_not(self):
        matters.move(self.paths, "1", self.second)
        for over in ({"state": "done"}, {"state": "active"}):
            self.write_status(self.second, **over)
            self.assertEqual(self.page()[0], ["1"] if over["state"] == "done" else [])
        with core.edit_run(self.paths, self.second) as run:
            run["state"] = "stopped"
        self.assertEqual(self.page()[0], ["1"])
        core.cmd_answer(self.sh, self.paths, 1, "print shop")
        self.assertEqual(self.page()[0], [])

    def test_the_question_of_the_run_itself_is_the_card_then(self):
        matters.move(self.paths, "1", self.second)
        self.write_status(self.second, state="blocked", needs_owner="do: buy the paper")
        core.sync_asks(self.paths)
        self.assertEqual(self.page()[0], ["2"])

    def test_an_answered_question_stands_with_the_run_that_asked(self):
        self.write_status(self.rid, state="blocked", needs_owner=LOOK)
        core.cmd_answer(self.sh, self.paths, 1, "1 \u00b7 The recipe book on paper: print shop")
        waits, works = self.page()
        self.assertEqual((waits, works[self.rid]), ([], [("1", WORDS["title"])]))

    def test_an_answer_nobody_took_on_is_named(self):
        with core.edit_run(self.paths, self.rid) as run:
            run["state"] = "stopped"
        with mock.patch.object(core, "cmd_send", side_effect=core.DispatchError("no terminal")):
            self.assertFalse(core.cmd_answer(self.sh, self.paths, 1, "print shop")["delivered"])
        self.assertIn("1 is answered, but the agent that asked was finished", " ".join(page_words.to_mend(self.paths)))
        self.assertNotIn("1 is answered", " ".join(page_words.to_mend(self.paths, time.time() + 2 * 86400)))
        with self.assertRaisesRegex(core.DispatchError, "--for <number>"):
            matters.chosen(self.paths, "demo-a", [])
        matters.move(self.paths, "1", self.second)
        self.assertNotIn("1 is answered", " ".join(page_words.to_mend(self.paths)))
        self.assertEqual(self.page()[1][self.second][0][0], "1")

    def test_a_rejected_work_leaves_nothing_to_take_on(self):
        core.cmd_reject(self.paths, self.rid, "it looks bad")
        self.assertEqual((matters.left(self.paths), matters.chosen(self.paths, "demo-a", [])), ([], []))

    def test_a_start_asks_which_matter_it_is_for(self):
        with self.assertRaisesRegex(core.DispatchError, f"1 \u00b7 {WORDS['title']}.*--for none"):
            matters.chosen(self.paths, "demo-a", [])
        self.assertEqual((matters.chosen(self.paths, "demo-a", ["none"]), matters.chosen(self.paths, "demo-b", [])), ([], []))
        for wrong in (["77"], ["none", "1"], ["nothing-such"]):
            self.assertRaises(core.DispatchError, matters.chosen, self.paths, "demo-a", wrong)
        with mock.patch.dict("os.environ", {"UML_ROLE": "lead"}):
            self.assertEqual(matters.chosen(self.paths, "demo-a", []), [], "a lead's own helper")
            self.assertRaises(core.DispatchError, matters.chosen, self.paths, "demo-a", ["1"])
        matters.move(self.paths, "1", self.second)
        self.assertEqual(matters.chosen(self.paths, "demo-a", []), [], "somebody does it already")

    def test_only_a_run_that_goes_on_and_not_the_one_that_waits(self):
        self.assertRaisesRegex(core.DispatchError, "itself asks 1", matters.move, self.paths, "1", self.rid)
        self.assertRaisesRegex(core.DispatchError, "is finished", matters.move, self.paths, "1", self.other(state="stopped"))
        self.assertRaises(core.DispatchError, matters.move, self.paths, "1", "no-such-run")

    def test_a_card_without_a_number_goes_off_and_one_matter_has_one_run(self):
        page_words.note(self.paths, "chess", kind="decide", title="The chess puzzle: more?", why="w", about="Solve one of them", answer="")
        matters.move(self.paths, "chess", self.second)
        self.assertEqual((self.page()[0], self.page()[1][self.second]), (["1"], [("chess", "The chess puzzle: more?")]))
        matters.move(self.paths, "1", self.second)
        third = self.other()
        matters.move(self.paths, "1", third)
        self.assertEqual({k: [i for i, _ in v] for k, v in self.page()[1].items() if v}, {self.second: ["chess"], third: ["1"]})

    def test_a_damaged_record_stops_nothing(self):
        for bad in (5, [1], [{"id": 1}], {"id": "1"}):
            with core.edit_run(self.paths, self.second) as run:
                run["matters"] = bad
            self.assertEqual(self.page()[0], ["1"])

    def test_the_commands(self):
        tool = [sys.executable, "-B", str(Path(core.__file__).with_name("dispatch"))]
        said = subprocess.run([*tool, "note", "1", "--in-work", "x", "--title", "t"], capture_output=True, text=True, env={"UML_STATE": str(self.paths.state), "PATH": "/usr/bin:/bin", "HOME": self.tmp.name})
        self.assertIn("--in-work: alone", said.stderr)


class TestAStepIsNamed(MatterBase):
    def put(self, **card):
        return page_words.note(self.paths, "x", **{"kind": "do", "title": "Install the program", "why": "The printer works with it", "about": "Open the page and press Install", **card})

    def test_a_card_of_what_an_agent_does_is_refused(self):
        with self.assertRaisesRegex(core.DispatchError, "does not wait for the person.*--in-work"):
            page_words.note(self.paths, "1", about=CARD)
        self.assertRaises(core.DispatchError, self.put, about=CARD)

    def test_nothing_is_needed_from_you(self):
        for text in ("Nothing is needed from you now. The agent works on it", "No action needed", "You don't have to do anything", "Nothing to do yet", "Just wait", "No answer is required from you",
                     "Nothing else is needed from you", "Nothing more from you"):
            for name in ("about", "why", "advice"):
                with self.subTest(text=text, name=name):
                    self.assertRaisesRegex(core.DispatchError, "does not wait", self.put, **{name: text})
        self.assertRaisesRegex(core.DispatchError, "does not wait", self.put, title="Nothing is needed from you")

    def test_a_real_step_passes(self):
        for text in ("Open the page and press Publish. Nothing else is needed from you", "Install it and sign in, nothing more is needed from you", "A yes: it is published. A no: nothing is needed from you",
                     "If it opens, nothing is needed from you; if not, write to me", "Wait five minutes and press Update", "Nothing is published until you press the button"):
            with self.subTest(text):
                self.put(about=text)
        page_words.note(self.paths, "r", kind="read", title="A report", why="Nothing is needed from you, only for information", link="https://shop.example/r")

    def test_a_language_of_the_workshop(self):
        """The rule knows English and what the workshop has added; such words are not words of consent."""
        self.put(about="Heute nichts zu tun")
        german = speech.Speech(("words/de.json", speech.parse("words/de.json", json.dumps(GERMAN))))
        with mock.patch.object(speech, "local", return_value=german):
            for name in ("about", "why", "advice"):
                self.assertRaisesRegex(core.DispatchError, "nichts zu tun.*does not wait", self.put, **{name: "Heute nichts zu tun"})
            self.assertRaisesRegex(core.DispatchError, "does not wait", self.put, about="Just wait")
            for fine in ("Open the page and press Install. Sonst nichts zu tun", "Wenn es klappt, nichts zu tun"):
                self.put(about=fine)
        self.assertFalse(german.readable("nichts zu tun"))

    def test_a_card_written_before_is_named(self):
        data = live_page.words(self.paths)
        data["notes"]["1"] = {"title": "The book: both proofs are for it", "about": CARD, "answer": ""}
        core.write_json(live_page.folder(self.paths) / "words.json", data)
        self.assertIn("no step of the person is named: 1", " ".join(page_words.to_mend(self.paths)))
        page_words.note(self.paths, "1", **{**WORDS, "kind": "decide"})
        self.assertNotIn("no step", " ".join(page_words.to_mend(self.paths)))


if __name__ == "__main__":
    unittest.main()
