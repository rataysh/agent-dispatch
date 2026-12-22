"""Policy: card fields, scope, consents, independent verification. Git is real and temporary."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cards  # noqa: E402
import gates  # noqa: E402
import policy  # noqa: E402
import test_dispatch as td  # noqa: E402

PLACES = td.demo.book().by_card()


class TestCard(unittest.TestCase):
    def test_bad_values_are_named(self):
        good = {"strictness": "strict", "validate": True, "publish": ["site", "feed-draft"], "workspace": "main"}
        self.assertEqual(cards.card_problems(good, PLACES), [])
        self.assertEqual(cards.card_problems({}), [])
        self.assertEqual(cards.card_problems({"publish": "none"}, PLACES), [])
        self.assertEqual(cards.card_problems({"strictness": "prototype", "validate": True}), [])
        for card in ({"strictness": "strict"}, {"strictness": "strict", "validate": False}):
            self.assertIn("strict needs validate: true", "".join(cards.card_problems(card)))
        for key, value in (("strictness", "hard"), ("validate", "yes"),
                           ("publish", ["prod"]), ("publish", ["store-internal"]), ("workspace", "own")):
            with self.subTest(key=key):
                self.assertIn(key, "".join(cards.card_problems({key: value}, PLACES)))

    def test_scope(self):
        self.assertEqual(cards.split_scope("projects/a/src/, `tools/x` ./docs"), ["projects/a/src", "tools/x", "docs"])
        self.assertTrue(cards.in_scope("projects/a/x.js", ["projects/a"]))
        self.assertFalse(cards.in_scope("projects/ab/x.js", ["projects/a"]))
        self.assertTrue(cards.in_scope("work/problems/x.md", ["projects/a"]))
        self.assertTrue(cards.in_scope("CLAUDE.md", ["."]))
        self.assertEqual(cards.default_scope("hub", {}), ["."])
        self.assertEqual(cards.default_scope("g", {"sparse_extra": ["projects/demo-kit/"]}), ["projects/g", "projects/demo-kit"])
        read_only = cards.default_scope("g", {"sparse_extra": ["tools/x"], "sparse_read": ["projects/demo-a"]})
        self.assertEqual(read_only, ["projects/g", "tools/x"])
        self.assertFalse(cards.in_scope("projects/demo-a/src/a.js", read_only))


class TestApprovals(unittest.TestCase):
    def ask(self, what, go="merge", kind="decide"):
        return {"kind": kind, "what": what, "go": go}

    def test_yes(self):
        for text in ("go", "Yes", "ok, do it", "publish"):
            self.assertTrue(policy.is_yes(text), text)
        for text in ("yes, but after the release", "don't", "godot", "when there is time", "let's do it later", "yes?", ""):
            self.assertFalse(policy.is_yes(text), text)

    def test_answer_gives_only_what_was_asked(self):
        run = {}
        self.assertEqual(policy.approve_from_answer(run, self.ask("merge the \"storm\" mode into main"), "go"), ["merge"])
        self.assertEqual(policy.approve_from_answer({}, self.ask("merge and publish to the site", go="merge and publish"), "go"), ["merge", "publish"])
        self.assertEqual(policy.approve_from_answer({}, self.ask("merge and publish to the site"), "go"), ["merge"])  # recommended: only merge
        self.assertEqual(policy.approve_from_answer({}, self.ask("merge without publishing to the site"), "go"), ["merge"])
        self.assertEqual(policy.approve_from_answer({}, self.ask("change the colour of the button"), "go"), [])
        self.assertEqual(policy.approve_from_answer({}, self.ask("merge", go="do not merge, wait"), "go"), [])
        self.assertEqual(policy.approve_from_answer({}, self.ask("merge"), "no"), [])
        self.assertEqual(policy.approve_from_answer({}, self.ask("merge", kind="do"), "go"), [])
        self.assertEqual(run["approvals"][0]["words"], "go")

    def test_tricky_answers_open_nothing(self):
        ask = self.ask("merge the demo and publish to the site", go="merge and publish")
        self.assertEqual(policy.approve_from_answer({}, ask, "go"), ["merge", "publish"])
        for text in ("go, but only after I check it", "publish to the site? no", "don't publish to the site yet", "yes, not the site", "ship it when tests pass",
                     "go ahead with the shelf, leave the site alone", "ok to merge, hold the release", "sure, publish everywhere except the store", "I'd rather not",
                     "go tomorrow", "yes, once I have played it", "yes?", "is it ready to go?", "ok, let me see it first", "go at 18:00", "go on 12/25", "yes, in an hour",
                     "yes, this evening", "yes, with my approval", "ok, none of it", "ok, cancel it", "ok, revert that", "ok, move on", "ok, enough", "ok, take it out", "ok, work on it",
                     "go on", "yes or no", "yes and no", "yes, send it to me", "yes, show me the build", "yes, I can do it", "ok, is it done", "ok, have you tested it", "yes, just the shelf",
                     "yes, everything but the site", "ok but fix the button", "yes, fix the button", "ok, I know", "ok, put it away", "yes, as a draft", "go 👎", "yes, release to 10%",
                     "merge conflicts are left", "ok, understood", "go ahead, not", "yes, never", "yes, make it bigger", "ok, let me think", "deploy is broken", "go, dont publish",
                     "release notes are ready", "yes, I want to see it", "ok, forget it", "yes, assuming it works", "ok, stop", "go away", "yes, skip this one", "approved by whom?",
                     "publish to the site in 2027", "publish to the site? yes", "yes, provided it is tested", "go, minus the site", "yes; no", "ok not ok", "yes, was it tested", "yes, publish by hand",
                     "yes, send it to the team", "yes, send it to us", "yes, for friends", "yes, to the team", "ok, I want a new version", "ok, do the new version", "okay, thanks, but no thanks"):
            with self.subTest(text=text):
                self.assertEqual(policy.approve_from_answer({}, ask, text), [])

    def test_natural_answers_open(self):
        ask = self.ask("merge the demo and publish to the site", go="merge and publish")
        for text in ("go", "Yes!", "ok, do it", "yes, please", "yep, ship it", "go ahead", "ok, thanks", "yes, publish it now", "go 👍", "yes, to the site"):
            with self.subTest(text=text):
                self.assertEqual(policy.approve_from_answer({}, ask, text), ["merge", "publish"])
        for text in ("yes, looks great", "go, everyone loves it", "ok, very nice"):
            self.assertEqual(policy.approve_from_answer({}, self.ask("merge the demo"), text), ["merge"], text)

    def test_a_question_may_name_the_run(self):
        """An unknown word may be a condition; the run's title and project are known names. In a merge only the recommendation counts."""
        self.assertEqual(policy.approve_from_answer({}, self.ask("merge the invoice exporter"), "go"), ["merge"])
        self.assertEqual(policy.approve_from_answer({}, self.ask("publish the invoice exporter to the site", go="publish"), "go"), [])
        ask = self.ask("merge zephyr", go="merge zephyr")
        self.assertEqual(policy.approve_from_answer({}, ask, "go"), [])
        self.assertEqual(policy.no_consent(ask, "go", []), (["merge"], policy.UNREAD))
        self.assertEqual(policy.approve_from_answer({"title": "Zephyr levels"}, ask, "go"), ["merge"])
        self.assertEqual(policy.approve_from_answer({"project": "zephyr-run"}, self.ask("publish zephyr to the site", go="publish"), "go"), ["publish"])
        self.assertEqual(policy.approve_from_answer({}, ask, "go, merge"), ["merge"])  # the owner named the action

    def places(self, what, go="publish", text="go"):
        run = {}
        given = policy.approve_from_answer(run, self.ask(what, go=go), text)
        return policy.approval_targets(run["approvals"][-1]) if "publish" in given else []

    def test_publish_consent_names_exact_places(self):
        self.assertEqual(self.places("publish to the site"), ["site"])
        self.assertEqual(self.places("send the draft to the feed", go="send"), ["feed-draft"])
        self.assertEqual(self.places("release 1.2 to Demo Store", go="to the closed test"), ["store-alpha"])
        self.assertEqual(self.places("release to beta or production", go="to beta"), ["store-beta"])
        self.assertEqual(self.places("release to beta", text="go, release to production"), ["store-production"])
        self.assertEqual(self.places("publish to the site", text="publish"), ["site"])
        self.assertEqual(self.places("release to production", text="yes, to internal"), ["store-internal"])
        self.assertEqual(self.places("publish to the site and to the feed", go="both"), ["site", "feed-draft"])
        self.assertEqual(self.places("publish to the site and to the feed", go="only the site"), ["site"])
        self.assertEqual(self.places("which videos to send to the feed as drafts", go="the first three"), ["feed-draft"])
        self.assertEqual(self.places("update the description of the game in Demo Store"), ["store-listing"])
        self.assertIn("plain", policy.no_consent(self.ask("publish to the site"), "fine, publish it", [])[1])
        for what, go, text in (("release to Demo Store", "release", "go"), ("publish to the site", "option 2", "go"),
                               ("release to beta or production", "release", "go"), ("publish to the site", "publish to the feed", "go"),
                               ("publish to the site", "publish", "go, to Demo Store"), ("merge the animation for the feed", "merge", "go"),
                               ("release to production", "release", "yes, to the inner one"), ("publish to the site", "go", "yes, tomorrow"),
                               ("publish to the site", "go", "let's postpone it"), ("publish to the site", "go", "ok, changes"),
                               ("publish to the site", "merge, publish tomorrow", "go"), ("publish to the site", "refuse to publish", "go"),
                               ("publish to the site", "publish on Monday", "go"), ("merge the publication of the score to the site", "yes", "go"),
                               ("release to production", "release on December 25", "go"), ("prepare a release to production", "yes", "go"),
                               ("release to production", "yes", "yes, and to production in January"), ("release to production", "yes", "yes?"),
                               ("release to production", "yes", "yes, the first three"), ("release to production", "release, but to 10%", "go")):
            with self.subTest(what=what, go=go, text=text):
                self.assertEqual(self.places(what, go, text), [])

    def test_unclear_place_is_said_aloud(self):
        ask = self.ask("release to Demo Store", go="release")
        self.assertEqual(policy.no_consent(ask, "go", []), (["publish"], policy.UNCLEAR))
        self.assertEqual(policy.no_consent(self.ask("merge"), "go, and publish to the site", ["merge"]), (["publish"], policy.UNCLEAR))
        self.assertIsNone(policy.no_consent(self.ask("merge the animation for the feed"), "go", ["merge"]))
        hint = td.core.answer_text(ask, "go", (["publish"], policy.UNCLEAR))
        for phrase in td.demo.book().phrases():
            self.assertIn(phrase, hint)
        self.assertNotRegex(hint, "(?i)tik" + "tok|google")

    def test_old_record_opens_only_the_place_it_names(self):
        old = lambda words, what="": policy.approval_targets({"kind": "publish", "words": words, "what": what})
        self.assertEqual(old("go", "publish to the site"), ["site"])
        self.assertEqual(old("let's also update the site right away"), ["site"])
        self.assertEqual(old("go", "release to beta"), ["store-beta"])
        self.assertEqual(old("publish"), [])
        self.assertEqual(old("not to production"), [])

    def test_reject_takes_back_publishing(self):
        run = {}
        policy.approve(run, ["merge", "publish"], "go", to=["site"])
        policy.reject(run, "bad")
        self.assertEqual(run["approvals"], [])

    def test_used_once(self):
        run = {}
        policy.approve(run, ["merge", "publish"], "go")
        policy.use_approvals(run, "merge")
        self.assertEqual([a["kind"] for a in run["approvals"]], ["publish"])


class TestValidation(td.MergeBase):
    card = {"validate": True}

    def check(self):
        gates.require_validation(self.sh, self.card, self.paths.state, "x", self.wt)

    def verdict(self, text):
        path = gates.validation_file(self.paths.state, "x")
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)

    def head(self):
        return self.sh.git(self.wt, "rev-parse", "HEAD")[1].strip()

    def test_pass_is_for_this_change_only(self):
        self.commit(self.wt, "b.txt", "b\n")
        with self.assertRaisesRegex(policy.Refused, "there is no independent validation"):
            self.check()
        self.verdict(f"commit: {self.head()}\nFAIL: the button is hidden\n")
        with self.assertRaisesRegex(policy.Refused, "the button is hidden"):
            self.check()
        self.verdict("all is well\nPASS\n")
        with self.assertRaisesRegex(policy.Refused, "not about these changes"):
            self.check()
        self.verdict(f"commit: `{self.head()}`\ncriteria 3/3\n**PASS**\n")
        self.check()
        self.commit(self.wt, "c.txt", "c\n")
        with self.assertRaisesRegex(policy.Refused, "not about these changes"):
            self.check()

    def test_pass_survives_a_clean_rebase(self):
        self.commit(self.wt, "b.txt", "b\n")
        self.verdict(f"commit: {self.head()}\nPASS\n")
        self.other_push("z.txt", "z\n")
        td.git(self.wt, "fetch", "origin", "main")
        td.git(self.wt, "rebase", "origin/main")
        self.check()

    def test_not_strict_project_needs_nothing(self):
        gates.require_validation(self.sh, {"validate": False}, self.paths.state, "x", self.wt)


if __name__ == "__main__":
    unittest.main()
