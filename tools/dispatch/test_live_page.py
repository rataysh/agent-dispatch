"""The live page: what it shows, what a card must be, and that a copied answer is a consent only by the ordinary rules."""
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import live_page  # noqa: E402
import page_card  # noqa: E402
import page_words  # noqa: E402
import test_dispatch as td  # noqa: E402

ASK = "publish the new version to the site · yes / no · yes"


class PageBase(td.Base):
    def setUp(self):
        super().setUp()
        self.rid = self.start()["run_id"]
        self.alive("working")

    def alive(self, state):
        self.sh.terminals = [{"handle": "own_1", "paneKey": "tab1:leaf1"}]
        self.sh.agents = [{"paneKey": "tab1:leaf1", "state": state, "updatedAt": time.time() * 1000}]

    def ask(self, text=ASK, state="done"):
        self.write_status(self.rid, state=state, needs_owner=text)
        core.sync_asks(self.paths)

    def view(self):
        return live_page.view(self.paths, core.snapshot(self.sh), time.time())


class TestWhatIsShown(PageBase):
    def test_a_question_without_words_of_the_dispatcher_and_with_them(self):
        self.ask("look at the paint samples https://shop.example/a?b=1 · fine / redo · take the blue one")
        it = self.view()["waiting"][0]
        self.assertEqual((it["title"], it["link"], it["copy"], it["whole"]), ("look at the paint samples", "https://shop.example/a?b=1", "1 · look at the paint samples: go", True))
        page_words.note(self.paths, "1", title="Paint for the door.", why="The door is painted next", about="Do you like them?", answer="yes, take the blue one")
        it = self.view()["waiting"][0]
        self.assertEqual((it["about"], it["copy"]), ("Do you like them?", "1 · Paint for the door: yes, take the blue one"))
        page_words.note(self.paths, "1", answer="")
        it = self.view()["waiting"][0]
        self.assertEqual((it["copy"], it["whole"]), ("1 · Paint for the door: ", False), "nothing to recommend: only the beginning")

    def test_a_step_of_the_person_is_never_answered_for_them(self):
        self.ask("do: sign in to the console · now / later · now")
        it = self.view()["waiting"][0]
        self.assertEqual((it["title"], it["copy"], it["whole"]), ("sign in to the console", "1 · sign in to the console: ", False))

    def test_an_answered_or_withdrawn_question_leaves_by_itself(self):
        self.ask()
        page_words.note(self.paths, "1", title="The new version", why="w", about="a")
        core.cmd_answer(self.sh, self.paths, 1, "go")
        self.assertEqual(self.view()["waiting"], [])
        self.ask("another one · yes / no · yes")
        self.assertEqual(len(self.view()["waiting"]), 1)
        self.write_status(self.rid, needs_owner="none")  # the watcher has not compared the list yet
        self.assertEqual(self.view()["waiting"], [])

    def test_items_without_a_number_stay_until_dropped(self):
        page_words.note(self.paths, "posters", kind="decide", title="Print two posters tomorrow", why="w", about="a", answer="yes")
        self.assertEqual(self.view()["waiting"][0]["copy"], "«Print two posters tomorrow»: yes")
        page_words.note(self.paths, "posters", drop=True)
        self.assertEqual(self.view()["waiting"], [])

    def test_work_is_only_what_goes_on(self):
        how = lambda: [w["how"] for w in self.view()["working"]]  # noqa: E731
        self.write_status(self.rid, state="active")
        self.assertEqual(how(), ["works"])
        self.write_status(self.rid, state="idle")
        self.assertEqual(how(), ["rests"])
        self.write_status(self.rid, state="active", needs_owner=ASK)
        self.assertEqual(how(), ["works"], "it asked and goes on")
        for state in ("done", "idle", "blocked"):
            self.write_status(self.rid, state=state, needs_owner=ASK)
            self.assertEqual(how(), [], f"{state}: only the person is waited for")
        self.write_status(self.rid, state="done")
        self.assertEqual(how(), [])
        core.write_json(self.paths.sent / f"{self.rid}.json", time.time() + 5)
        self.assertEqual(how(), ["works"], "it has got a new message")
        self.sh.terminals = []
        self.assertEqual(how(), ["stopped"])

    def test_steps(self):
        with self.assertRaisesRegex(core.DispatchError, "5 at most"):
            page_words.steps(self.paths, list("abcdef"))
        page_words.steps(self.paths, ["one", "two"])
        self.assertEqual(self.view()["next"], ["one", "two"])


class TestCards(PageBase):
    READ = {"kind": "read", "title": "Why the tomatoes froze", "why": "You asked about it", "link": "https://shop.example/r"}
    DO = {"kind": "do", "title": "Print five posters", "why": "The shop window is empty", "about": "Open the page and press Publish"}

    def put(self, key, **card):
        return page_words.note(self.paths, key, **card)

    def refused(self, message, /, key="x", **card):
        with self.assertRaisesRegex(core.DispatchError, message):
            self.put(key, **card)

    def test_a_card_says_what_it_is_why_and_what_to_do(self):
        self.refused("--kind is needed", title="t", why="w")
        self.refused("--why is needed", **{**self.READ, "why": None})
        self.refused("--link is needed", **{**self.READ, "link": None})
        self.refused("--about is needed", **{**self.DO, "about": None})
        self.refused("--about is needed", kind="decide", title="t", why="w", answer="yes")
        self.refused("--answer is needed", kind="decide", title="t", why="w", about="a")
        self.refused("closed by a button", **self.DO, answer="done")
        self.ask()
        self.refused("--why is needed", key="1", title="The new version", about="a")
        self.refused("a report needs none", key="1", **self.READ)

    def test_the_card_of_24_december_is_refused(self):
        """A report, a decision and a ready answer in one card: the person read the report and did not know what to answer, or how to close it."""
        self.refused("a report is only read", **self.READ, advice="yes", answer="The autumn menu on 3 March, 10:00: yes")

    def test_words_only_an_agent_understands_are_refused(self):
        for odd in ("see shop-1224-153427", "merged as 8f0e641a4c", "run `dispatch inbox`", "open ~/code/shop", "open /Users/<name>/shop"):
            self.refused("says nothing to the person", **{**self.READ, "why": odd})
        for fine in ("Folder Documents/code/shop in Finder", "1200345 visits", "and/or", "a facade", "+49-1234-567890", "code a1b2c3d, order 4500123e"):
            page_card.one_line("--why", fine, 200)
        self.put("x", **{**self.DO, "about": "In the terminal: cd /Users/<name>/shop && claude"})

    def test_kinds_are_in_order_and_closed_by_a_press_or_an_answer(self):
        self.ask()
        self.put("report", **self.READ)
        self.put("drafts", kind="rate", title="New drafts", why="They follow the first ones", link="https://shop.example/c")
        self.put("posters", **self.DO)
        self.assertEqual([(it["kind"], it["press"]) for it in self.view()["waiting"]], [("decide", False), ("do", True), ("rate", True), ("read", True)])

    def test_a_second_card_about_the_same_thing_is_refused(self):
        self.put("report", **self.READ)
        self.refused("already has this: report", key="tomatoes", **{**self.READ, "title": "Another name"})
        self.refused("already has this: report", key="tomatoes", **{**self.DO, "title": "Why did the tomatoes froze"})
        self.put("report", title="Why the tomatoes froze in March")
        self.put("tomatoes", **{**self.READ, "title": "The second half"}, separate=True)
        self.assertEqual(page_words.to_mend(self.paths), [])
        self.put("menu", kind="decide", title="Print the autumn menu on Friday?", why="w", about="a", link=self.READ["link"], answer="yes")
        page_words.press(self.paths, "report")
        self.refused("already read and closed", key="again", **{**self.READ, "link": "https://shop.example/new", "title": "Why the tomatoes froze in March"})

    def test_what_lies_too_long_leaves_or_is_named(self):
        self.put("report", **self.READ)
        self.put("posters", **self.DO)
        self.put("drafts", kind="rate", title="New drafts", why="w", link="https://shop.example/c", until="2126-12-27 18:00")
        self.assertEqual(page_words.to_mend(self.paths), [])
        now = time.time() + 8 * 86400
        said = page_words.to_mend(self.paths, now)
        self.assertEqual(len(said), 1)
        self.assertIn("still needed", said[0])
        self.assertEqual([it["id"] for it in live_page.view(self.paths, None, now)["waiting"]], ["posters", "drafts"], "a report left by itself")
        self.put("posters", until="2020-01-01")
        self.assertIn("The time of a card is over: posters", " ".join(page_words.to_mend(self.paths)))
        self.refused("--until", key="posters", until="tomorrow")

    def test_cards_of_the_previous_version_are_shown_and_named(self):
        core.write_json(live_page.folder(self.paths) / "words.json", {"notes": {"drafts": {"title": "Drafts", "free": True}, "pub": {"title": "Publish the shop?", "about": "a", "answer": "yes", "free": True}}})
        core.write_json(live_page.folder(self.paths) / "labels.json", {"lang": "de", "title": "Zentrale"})
        self.assertEqual([(it["kind"], it["press"]) for it in self.view()["waiting"]], [("decide", False), ("do", True)])
        self.assertFalse(page_words.press(self.paths, "pub"), "maybe a decision: never closed by a press")
        said = " ".join(page_words.to_mend(self.paths))
        self.assertIn("do not say why they are there: pub, drafts", said)
        self.assertIn("not translated yet", said)
        self.put("drafts", kind="rate", why="w", link="https://shop.example/c")
        self.assertNotIn("drafts", " ".join(page_words.to_mend(self.paths)))

    def test_different_cards_pass_and_the_doubtful_are_asked_about(self):
        ask = lambda key, title, **more: self.put(key, **{"kind": "decide", "title": title, "why": "w", "about": "a", "answer": "yes", **more})  # noqa: E731
        link = "https://shop.example/r"
        ask("price", "Raise the price of the subscription?", link=link)
        self.assertNotIn("the same as", ask("forum", "Close the old forum?", link=link))
        ask("site", "Publish Shop to the site?")
        self.assertIn("the same as site", ask("store", "Publish Shop to the store?"))
        self.assertIn("Two cards", " ".join(page_words.to_mend(self.paths)))
        self.put("store", separate=True)
        self.assertEqual(page_words.to_mend(self.paths), [])
        ask("menu", "Print the pumpkin poster on 3 March?")
        self.assertIn("the same as menu", ask("menu-two", "The pumpkin poster: printing on 3 March, 10:00?"))
        self.put("report", **self.READ)
        self.refused("already has this", key="again", **{**self.READ, "kind": "rate", "title": "Other", "link": self.READ["link"] + "#top"})

    def test_a_damaged_file_stops_nothing(self):
        for bad in ({"closed": ["a", {"key": "x", "note": {"title": "t"}}]}, {"notes": [1]}, {"notes": {"a": None, "b": {"free": True}, "c": {"title": "t", "free": True, "until": "x"}}}, {"next": 5}):
            core.write_json(live_page.folder(self.paths) / "words.json", bad)
            self.view(), page_words.to_mend(self.paths), core.detect_events(self.paths, None, {}, time.time())

    def test_two_agents_asking_the_same_are_named(self):
        self.put("a", **self.DO)
        self.put("b", **self.DO, separate=True)
        self.assertEqual(page_words.to_mend(self.paths), [], "the dispatcher has said they differ")
        data = live_page.words(self.paths)
        data["notes"]["b"].pop("separate")
        core.write_json(live_page.folder(self.paths) / "words.json", data)
        self.assertIn("Two cards about one thing? a", " ".join(page_words.to_mend(self.paths)))

    def test_a_step_marked_as_done_wakes_the_dispatcher_once(self):
        self.put("report", **self.READ)
        self.put("posters", **self.DO)
        seen, now = {}, time.time()
        for key in ("report", "posters"):
            self.assertTrue(page_words.press(self.paths, key))
        self.assertFalse(page_words.press(self.paths, "posters"), "it is closed already")
        self.assertEqual(core.detect_events(self.paths, None, seen, now), [], "a minute to change one's mind")
        self.assertEqual(core.detect_events(self.paths, None, seen, now + 90), ["the person pressed \"done\" on the page: posters · Print five posters"])
        self.assertEqual(core.detect_events(self.paths, None, seen, now + 120), [])
        self.assertIn("Closed by the person on the page", " ".join(page_words.to_mend(self.paths)))

    def test_a_decision_is_never_closed_by_a_press(self):
        self.put("menu", kind="decide", title="Print the menu on Friday?", why="w", about="a", answer="yes")
        self.assertFalse(page_words.press(self.paths, "menu"))
        self.assertEqual(len(self.view()["waiting"]), 1)


class TestConsent(PageBase):
    def approvals(self):
        return core.load_run(self.paths, self.rid).get("approvals") or []

    def test_the_copied_answer_is_a_consent_and_only_its_own_words_are_judged(self):
        self.ask()
        page_words.note(self.paths, "1", title="Not now: the version after the holidays", why="w", about="a", answer="yes, publish to the site")
        it = core.cmd_answer(self.sh, self.paths, 1, self.view()["waiting"][0]["copy"])
        self.assertIsNone(it["no_consent"])
        self.assertEqual([(a["words"], a["targets"]) for a in self.approvals()], [("yes, publish to the site", ["site"])])
        self.assertEqual(it["seen_as"], "Not now: the version after the holidays")

    def test_what_the_person_changed_is_judged_with_the_rest(self):
        for said in ("1 · The new version: yes, but tomorrow", "wait. 1 · The new version: yes", "1 · The old version: yes", "1 · The new version:", "2 · The new version: yes"):
            with self.subTest(said=said):
                self.ask("none")
                self.ask()
                n = core.load_asks(self.paths)["items"][-1]["n"]
                page_words.note(self.paths, str(n), title="The new version", why="w", about="a")
                core.cmd_answer(self.sh, self.paths, n, said.replace("1 ·", f"{n} ·").replace("2 ·", f"{n + 1} ·"))
                self.assertEqual(self.approvals(), [])

    def test_a_title_that_is_a_question(self):
        self.ask()
        page_words.note(self.paths, "1", title="Publish the new version?", why="w", about="a", answer="yes, publish to the site")
        said = self.view()["waiting"][0]["copy"]
        self.assertEqual(said, "1 · Publish the new version? yes, publish to the site")
        self.assertIsNone(core.cmd_answer(self.sh, self.paths, 1, said)["no_consent"])
        self.assertEqual([a["words"] for a in self.approvals()], ["yes, publish to the site"])

    def test_consent_without_a_number(self):
        self.ask()
        self.assertEqual(core.cmd_approve(self.paths, self.rid, "publish", "1 · publish the new version to the site: yes, publish to the site"), ["site"])

    def test_an_answer_that_would_open_nothing_is_refused_when_written(self):
        self.ask()
        for answer in ("yes, but tomorrow", "sounds good", "yes, after the check"):
            with self.subTest(answer=answer), self.assertRaisesRegex(core.DispatchError, "would give no consent to publish"):
                page_words.note(self.paths, "1", title="The new version", why="w", about="a", answer=answer)
        page_words.note(self.paths, "1", title="The new version", why="w", about="a", answer="no, not now")
        self.assertEqual(self.approvals(), [], "trying an answer is not giving it")

    def test_agents_do_not_write_the_page(self):
        with mock.patch.dict(os.environ, {"UML_ROLE": "lead"}):
            for cmd in ("page", "note", "next"):
                with self.assertRaisesRegex(core.DispatchError, "the dispatcher does this"):
                    core.require_dispatcher(cmd, {}, self.paths)


if __name__ == "__main__":
    unittest.main()
