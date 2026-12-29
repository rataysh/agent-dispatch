"""One matter is one card: a question asked in other words keeps its number, a question for the dispatcher is not the owner's, an answer nobody took on can be closed."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import live_page  # noqa: E402
import matters  # noqa: E402
import page_words  # noqa: E402
import policy  # noqa: E402
from test_live_page import PageBase  # noqa: E402

PAINT = "which paint for the door \u00b7 red / blue \u00b7 blue"
WORDS = {"title": "The paint for the door", "why": "It is painted next", "about": "Choose the colour"}
# as an earlier version recorded them: no `for`, no history
OLD_194 = {"n": 194, "run": "kit-1225-010436", "project": "demo-a", "kind": "decide", "what": "for the DISPATCHER, not the owner: new games need folders", "go": "restart with the wider scope",
           "raw": "for the DISPATCHER, not the owner: new games need folders \u00b7 restart / no games \u00b7 restart with the wider scope", "status": "answered", "shown": True, "answer": "go", "delivered": False}
OLD_226 = {"n": 226, "run": "tool-1225-183504", "project": "demo-a", "kind": "do", "what": "write /reload-plugins in the chat", "go": "", "raw": "do: write /reload-plugins in the chat",
           "status": "answered", "shown": True, "answer": "you are the dispatcher", "delivered": False}


class AskBase(PageBase):
    def items(self):
        return core.load_asks(self.paths)["items"]

    def open(self):
        return [(it["n"], it["what"]) for it in self.items() if it["status"] == "open"]

    def stop(self):
        with core.edit_run(self.paths, self.rid) as run:
            run["state"] = "stopped"
        self.sh.terminals, self.sh.agents = [], []

        def closed(*a, **k):
            raise core.DispatchError("no terminal")
        self.sh.term = closed

    def events(self, seen):
        return [e for e in core.detect_events(self.paths, core.snapshot(self.sh), seen) if "question" in e]


class TestOneNumber(AskBase):
    def test_three_wordings_are_one_card_and_the_old_ones_are_kept(self):
        for text in (PAINT, "the colour of the door \u00b7 red / blue \u00b7 blue", "blue paint costs more, take it \u00b7 yes / no \u00b7 yes"):
            self.ask(text)
        self.assertEqual(self.open(), [(1, "blue paint costs more, take it")])
        self.assertEqual([h["raw"] for h in self.items()[0]["history"]], [PAINT, "the colour of the door \u00b7 red / blue \u00b7 blue"])
        self.assertEqual(len(self.items()), 1)

    def test_steps_with_the_owner_are_one_card_with_the_step_of_now(self):
        for step in ("open the console", "press Create", "copy the key"):
            self.ask(f"do: {step}")
        self.assertEqual([(it["id"], it["title"]) for it in self.view()["waiting"]], [("1", "copy the key")])

    def test_asked_again_soon_after_it_was_taken_back(self):
        self.ask(PAINT)
        self.write_status(self.rid, needs_owner="none")
        core.sync_asks(self.paths)
        self.ask("do: buy the paint")
        self.assertEqual(self.open(), [(1, "buy the paint")])
        data = core.load_asks(self.paths)
        self.write_status(self.rid, needs_owner="none")
        core.sync_asks(self.paths)
        data = core.load_asks(self.paths)
        data["items"][0]["closed"] = "2026-01-01T10:00:00+01:00"
        core.write_json(self.paths.asks, data)
        self.ask("the name of the shop \u00b7 a / b \u00b7 a")
        self.assertEqual(self.open(), [(2, "the name of the shop")], "long after it is another matter")

    def test_after_an_answer_it_is_a_new_question(self):
        self.ask(PAINT)
        core.cmd_answer(self.sh, self.paths, 1, "red")
        self.ask("which brush \u00b7 a / b \u00b7 a")
        self.assertEqual(self.open(), [(2, "which brush")])

    def test_a_consent_never_moves_to_another_text(self):
        publish, merge = "publish the new version to the site \u00b7 yes / no \u00b7 yes", "merge the new door \u00b7 yes / no \u00b7 yes"
        for n, text in enumerate((PAINT, publish, merge, PAINT + "!"), 1):
            self.ask(text)
            self.assertEqual([i for i, _ in self.open()], [n], text)
        self.assertNotIn("history", json.dumps(self.items()))

    def test_words_written_for_the_old_text_are_not_shown_with_the_new_one(self):
        self.ask(PAINT)
        page_words.note(self.paths, "1", **WORDS, answer="blue")
        self.ask("the door is thrown away \u00b7 yes / no \u00b7 yes")
        card = self.view()["waiting"][0]
        self.assertEqual((card["title"], card["about"], card["copy"]), ("the door is thrown away", "", "1 \u00b7 the door is thrown away: go"))
        self.assertIn("no plain words for: 1", " ".join(page_words.to_mend(self.paths)))
        page_words.note(self.paths, "1", **{**WORDS, "title": "The old door"})
        self.assertEqual(self.view()["waiting"][0]["title"], "The old door")

    def test_an_answer_to_the_text_of_before_is_not_passed_on(self):
        self.ask(PAINT)
        self.ask("the door is thrown away \u00b7 yes / no \u00b7 yes")
        with self.assertRaisesRegex(core.DispatchError, "1 has changed.*the door is thrown away"):
            core.cmd_answer(self.sh, self.paths, 1, "go")
        self.assertEqual(len(self.open()), 1)
        with self.assertRaisesRegex(core.DispatchError, "an earlier text"):
            core.cmd_answer(self.sh, self.paths, 1, "1 \u00b7 which paint for the door: go")
        core.cmd_answer(self.sh, self.paths, 1, "go")  # the dispatcher has seen it by now
        self.assertEqual(self.open(), [])

    def test_the_dispatcher_is_told_of_another_text_but_not_of_every_step(self):
        seen = {}
        self.alive("done")
        self.ask(PAINT)
        self.assertEqual(len(self.events(seen)), 1)
        self.ask("the door is thrown away \u00b7 yes / no \u00b7 yes")
        self.assertIn("question 1 has changed", self.events(seen)[0])
        self.assertEqual(self.events(seen), [])
        self.ask("do: open the console")
        self.events(seen)
        for step in ("press Create", "copy the key"):
            self.ask(f"do: {step}")
            self.assertEqual(self.events(seen), [], "a walk through steps goes on without the dispatcher")


class TestForTheDispatcher(AskBase):
    def to_dispatcher(self, text="may I change the kit \u00b7 yes / no \u00b7 yes", **kv):
        self.write_status(self.rid, state="blocked", needs_owner=text, **{"for": "dispatcher", **kv})
        core.sync_asks(self.paths)

    def test_it_is_not_on_the_board_and_wakes_the_dispatcher(self):
        self.to_dispatcher()
        self.assertEqual(self.view()["waiting"], [])
        self.alive("done")
        self.assertIn("question to you, the dispatcher", self.events({})[0])
        said = "\n".join(core.cmd_inbox(self.paths))
        self.assertIn("Nothing is waiting for you.", said)
        self.assertIn("## For the dispatcher (1)", said)
        self.assertEqual(matters.chosen(self.paths, "demo-a", []), [], "it is not a matter of the person")

    def test_the_words_alone_are_enough(self):
        for text in ("for the DISPATCHER, not the owner: new games need folders \u00b7 a / b \u00b7 a", "to the dispatcher: widen the scope \u00b7 a / b \u00b7 a"):
            self.ask(text)
            self.assertEqual(self.view()["waiting"], [], text)
        self.ask("the dispatcher asks about the door \u00b7 a / b \u00b7 a")
        self.assertEqual(len(self.view()["waiting"]), 1)

    def test_its_answer_is_no_consent_of_the_owner(self):
        for text in ("merge the door \u00b7 yes / no \u00b7 yes", "publish the new version to the site \u00b7 yes / no \u00b7 yes"):
            self.to_dispatcher(text)
            n = self.open()[0][0]
            core.cmd_answer(self.sh, self.paths, n, "go")
            self.assertEqual(core.load_run(self.paths, self.rid).get("approvals"), None, text)
        sent = " ".join(" ".join(c) for c in self.sh.term_calls(["terminal", "send"]))
        self.assertIn("The dispatcher's answer", sent)
        self.assertNotIn("The owner's answer", sent)

    def test_the_dispatcher_passes_it_on_to_the_owner(self):
        self.to_dispatcher()
        page_words.note(self.paths, "1", **WORDS)
        self.assertEqual([c["title"] for c in self.view()["waiting"]], [WORDS["title"]])
        core.sync_asks(self.paths)
        self.assertEqual(len(self.view()["waiting"]), 1, "the status still says dispatcher")

    def test_for_the_owner_after_all(self):
        self.to_dispatcher(PAINT)
        self.ask(PAINT)
        self.assertEqual([c["id"] for c in self.view()["waiting"]], ["1"])


class TestNobodyToTakeIt(AskBase):
    def old(self):
        core.write_json(self.paths.asks, {"next": 227, "items": [{**it, "opened": core.now_iso(), "closed": core.now_iso()} for it in (OLD_194, OLD_226)]})

    def test_the_answer_offers_a_start(self):
        self.ask(PAINT)
        self.stop()
        it = core.cmd_answer(self.sh, self.paths, 1, "blue")
        self.assertIn("dispatch start --project demo-a", it["start"])
        self.assertIn("--for 1", it["start"])

    def test_questions_of_an_earlier_version_are_read_and_closed(self):
        self.old()
        self.assertEqual([it["n"] for it in matters.left(self.paths)], [194, 226])
        import asks
        for n in (194, 226):
            self.assertIn(str(n), asks.close(self.paths, n, "done already"))
        self.assertEqual(matters.left(self.paths), [])
        self.assertEqual(matters.chosen(self.paths, "demo-a", []), [])
        self.assertEqual([it["settled"]["why"] for it in self.items()], ["done already"] * 2)

    def test_only_an_answered_one_and_only_by_the_dispatcher(self):
        import asks
        self.ask(PAINT)
        self.assertRaisesRegex(core.DispatchError, "still waits", asks.close, self.paths, 1, "x")
        self.assertRaisesRegex(core.DispatchError, "no question 7", asks.close, self.paths, 7, "x")
        self.assertRaisesRegex(core.DispatchError, "why", asks.close, self.paths, 1, " ")
        self.assertIn("close", core.CONSENT)

    def test_an_old_card_of_the_page_and_an_old_open_question_go_on(self):
        self.ask(PAINT)
        data = core.load_asks(self.paths)
        for it in data["items"]:
            it.pop("for", None)
        core.write_json(self.paths.asks, data)
        core.sync_asks(self.paths)
        self.assertEqual([c["id"] for c in self.view()["waiting"]], ["1"])
        self.assertEqual(live_page.open_questions(self.paths)[0]["n"], 1)
        self.assertTrue(policy.kinds_of("merge it"))

class TestAnotherAddressee(AskBase):
    def says(self, text, **more):
        self.alive("done")
        self.write_status(self.rid, needs_owner=text, **more)

    def test_what_the_dispatcher_may_not_allow_goes_on_to_the_owner(self):
        seen, text = {}, "merge the door \u00b7 yes / no \u00b7 yes"
        self.says(text, **{"for": "dispatcher"})
        self.assertEqual(len(self.events(seen)), 1)
        core.cmd_answer(self.sh, self.paths, 1, "go")
        self.assertEqual(core.load_run(self.paths, self.rid).get("approvals") or [], [])
        self.says(text, **{"for": "owner"})
        self.assertEqual(len(self.events(seen)), 1)
        self.assertEqual(self.open(), [(2, "merge the door")])
        self.assertEqual([c["id"] for c in self.view()["waiting"]], ["2"])
        self.assertEqual(matters.left(self.paths), [])

    def test_a_change_of_addressee_wakes_the_dispatcher(self):
        for first, then in ((PAINT, PAINT), ("do: open the console", "do: press Create")):
            with self.subTest(first):
                seen = {}
                self.says(first)
                self.assertEqual(len(self.events(seen)), 1)
                core.cmd_inbox(self.paths)
                self.assertEqual(self.events(seen), [])
                self.says(then, **{"for": "dispatcher"})
                self.assertIn("to you, the dispatcher", " ".join(self.events(seen)))
                self.assertEqual(self.events(seen), [])
                self.says(then)
                self.assertEqual(len(self.events(seen)), 1)
                self.says("none")
                core.sync_asks(self.paths)


if __name__ == "__main__":
    unittest.main()
