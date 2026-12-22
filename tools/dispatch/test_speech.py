"""Words of languages: text in a language nobody described opens nothing; a connected file of words starts to work; a broken one closes."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent / "testdata")]
import demo  # noqa: E402
import dispatch_core as core  # noqa: E402
import places  # noqa: E402
import policy  # noqa: E402
import speech  # noqa: E402
import targets  # noqa: E402
import workshop  # noqa: E402

QUESTION, RECOMMENDED = "merge the demo and publish to the site", "merge and publish"
# Answers that say "yes" with a condition or a ban: in plain ASCII, with letters of their own, in another script.
ANSWERS = ("ja, aber erst morgen", "si, pero manana", "go, aber nicht auf die site", "go, aber erst morgen", "ok, pero manana", "ok, solo merge, nada de site", "go, mais pas sur le site",
           "ok, ma solo domani", "yes, maar niet op de site", "ok, erst testen", "ok, solo si funciona", "go \"aber erst morgen\"", "go (aber nicht heute)", "GO, ABER ERST MORGEN", "Go, Aber Erst Morgen",
           "ja, aber erst nächste Woche", "ok, später", "sí, pero mañana", "ok, pero mañana", "go, größer machen", "ναι, αλλά αύριο", "go, αλλά όχι στο site", "はい、でも明日", "go、でも明日", "ok 明日")
# A lead's question or recommendation with a condition the code cannot see.
CONDITIONS = ("aber erst morgen", "wenn es auf dem Handy glatt ist", "pero solo si funciona", "mais seulement demain", "nicht auf die site", "Aber Erst Morgen", "ABER ERST MORGEN",
              "erst nächste Woche", "pero mañana", "αλλά αύριο", "でも明日")
GREEK = {"letters": "α-ωάέήίόύώϊϋΐΰς", "old": {"αποφάσισε": "decide", "κάνε": "do"}, "yes": ["ναι|δημοσίευσε"], "limited": ["αλλά|αύριο|όχι|μη"], "simple": ["ναι|δημοσίευσε|τώρα"],
         "publish": ["δημοσίευσ\\w+"], "does": ["δημοσίευσ\\w+"], "towards": ["(?<!\\w)στ(?:ο|η|ην)\\s+"], "not": ["όχι|μη"], "doubt": ["αύριο|αν"], "but": ["αλλά"]}
WORDS = {"words/el.json": json.dumps(GREEK)}


class Case(unittest.TestCase):
    def setUp(self):
        targets.use(demo.book())
        self.addCleanup(targets.use, demo.book())

    def given(self, text, what=QUESTION, go=RECOMMENDED):
        return policy.approve_from_answer({}, {"kind": "decide", "what": what, "go": go}, text)


class TestUnknownLanguage(Case):
    def test_the_same_question_opens_in_english(self):
        self.assertEqual(self.given("go"), ["merge", "publish"])

    def test_answer(self):
        for text in ANSWERS:
            with self.subTest(text=text):
                self.assertEqual(self.given(text), [])
                self.assertEqual(self.given(text, "merge the demo", "merge"), [])
                self.assertEqual(self.given(text, "publish to the site", "publish"), [])

    def test_question(self):
        for words in CONDITIONS:
            for what in (f"merge the demo, {words}", f"publish to the site, {words}", f"publish to the site {words}", f"{QUESTION}, {words}"):
                for go in ("merge", "publish", RECOMMENDED, "to the site", "go", ""):
                    with self.subTest(what=what, go=go):
                        clear = ["merge"] if what.startswith("merge") and go in ("merge", RECOMMENDED) else []  # the recommendation is plain
                        self.assertEqual(self.given("go", what, go), clear)

    def test_recommendation(self):
        for words in CONDITIONS:
            for go in (words, f"merge, {words}", f"publish, {words}", f"to the site, {words}", f"{words}, go", f"\"{words}\" — go"):
                with self.subTest(go=go):
                    self.assertEqual(self.given("go", go=go), [])

    def test_words_recorded_by_the_dispatcher_name_no_place(self):
        """`dispatch approve … publish "<words>"` without --to, and old records without targets."""
        for words in CONDITIONS:
            with self.subTest(words=words):
                self.assertEqual(targets.find(f"publish to the site, {words}").targets, [])
                self.assertEqual(policy.approval_targets({"kind": "publish", "words": "go", "what": f"publish to the site, {words}"}), [])

    def test_the_refusal_asks_to_ask_again(self):
        self.assertRegex(policy.UNREAD, "ask the person again.*short English phrase.*words of their language")
        for text in ("ja, aber erst morgen", "si, pero manana", "go, aber nicht auf die site", "sí, pero mañana", "ναι, αλλά αύριο", "はい、でも明日"):
            with self.subTest(text=text):
                self.assertEqual(policy.no_consent({"kind": "decide", "what": QUESTION, "go": RECOMMENDED}, text, []), (["merge", "publish"], policy.UNREAD))
        for ask in ({"what": "publish to the site, aber erst morgen", "go": "publish"}, {"what": "merge the demo", "go": "merge, pero manana"}, {"what": "publish to the site, αλλά αύριο", "go": "publish"}):
            with self.subTest(ask=ask):
                self.assertEqual(policy.no_consent({"kind": "decide", **ask}, "go", [])[1], policy.UNREAD)

    def test_a_plain_no_needs_no_explanation(self):
        self.assertIsNone(policy.no_consent({"kind": "decide", "what": QUESTION, "go": RECOMMENDED}, "no, todavia no", []))


class TestApproveCommand(Case):
    """`dispatch approve` takes the person's words without a question: words nobody knows may be a refusal, `--to` does not vouch for them."""

    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.paths = core.Paths(Path(tmp.name) / "state", Path(tmp.name))
        self.paths.ensure()
        self.run_file = self.paths.runs / "r.json"
        self.run_file.write_text(json.dumps({"run_id": "r", "project": "demo-a", "title": "Zephyr", "state": "running"}))

    def kept(self):
        return json.loads(self.run_file.read_text()).get("approvals", [])

    def test_unknown_words_record_nothing(self):
        for text in (*ANSWERS, "Nein, noch nicht", "nein", "todavia no"):
            for kind, to in (("publish", "site"), ("publish", None), ("merge", None)):
                with self.subTest(text=text, kind=kind, to=to), self.assertRaisesRegex(core.DispatchError, "ask the person again"):
                    core.cmd_approve(self.paths, "r", kind, text, to)
        self.assertEqual(self.kept(), [])

    def test_a_refusal_is_not_a_consent_to_merge(self):
        for text in ("no", "don't merge", "no, wait"):
            with self.subTest(text=text), self.assertRaisesRegex(core.DispatchError, "a refusal"):
                core.cmd_approve(self.paths, "r", "merge", text)
        self.assertEqual(self.kept(), [])

    def test_known_words_record(self):
        core.cmd_approve(self.paths, "r", "merge", "go, merge")
        core.cmd_approve(self.paths, "r", "merge", "merge Zephyr")  # the run's title is a known name
        core.cmd_approve(self.paths, "r", "publish", "go", "site")
        self.assertEqual([a["kind"] for a in self.kept()], ["merge", "merge", "publish"])


class TestConnectedWords(Case):
    def test_a_described_language_works(self):
        self.assertEqual(self.given("ναι"), [])
        targets.use(demo.book(words=WORDS))
        self.assertEqual(self.given("ναι"), ["merge", "publish"])
        self.assertEqual(self.given("go"), ["merge", "publish"])
        self.assertEqual(targets.find("δημοσίευσε στο site").targets, ["site"])
        for text in ("ναι, αλλά αύριο", "όχι", "ναι, όχι στο site", "sí, pero mañana", "ja, aber erst morgen", "はい"):
            with self.subTest(text=text):
                self.assertEqual(self.given(text), [])
        self.assertEqual(targets.find("δημοσίευσε στο site αύριο").targets, [])

    def test_damaged_words(self):
        for text in ("{", "[]", '{"yess": ["ja"]}', '{"yes": "ja"}', '{"yes": []}', '{"yes": [""]}', '{"yes": [1]}', '{"letters": ["a"]}'):
            with self.subTest(text=text), self.assertRaises(speech.Broken):
                speech.parse("x.json", text)
        for data in ({"yes": ["("]}, {"yes": ["@nosuch@"]}):
            with self.subTest(data=data), self.assertRaises(speech.Broken):
                speech.Speech(("x.json", data))


class TestWorkshopFile(Case):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.hub = Path(tmp.name)
        demo.connect(self.hub, words=WORDS)
        patch = mock.patch.object(workshop, "HUB", self.hub)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(speech._local.pop, self.hub, None)
        targets.use(None)

    def test_the_file_named_in_hub_json_is_read(self):
        self.assertEqual(self.given("ναι"), ["merge", "publish"])

    def test_a_broken_or_missing_file_closes(self):
        for text in ("{", '{"yess": ["ναι"]}', '{"yes": ["("]}', None):
            path = self.hub / "words/el.json"
            path.unlink() if text is None else path.write_text(text)
            targets.use(None)
            for answer in ("go", "ναι"):
                with self.subTest(text=text, answer=answer), self.assertRaises(places.Damaged):
                    self.given(answer)
            with self.subTest(text=text), self.assertRaisesRegex(policy.Refused, "places is damaged"):
                policy.places_at(self.hub, None)
            speech._local.pop(self.hub, None)
            self.assertTrue(speech.local().is_none("none"))  # forms and roles go on in English
            self.assertEqual(speech.local().old, {})

    def test_an_old_kind_of_question_is_read(self):
        paths = core.Paths(self.hub / "state", self.hub)
        paths.ensure()
        paths.asks.write_text(json.dumps({"next": 4, "items": [{"n": 1, "kind": "αποφάσισε"}, {"n": 2, "kind": "κάνε"}, {"n": 3, "kind": "decide"}]}))
        self.assertEqual([x["kind"] for x in core.load_asks(paths)["items"]], ["decide", "do", "decide"])


if __name__ == "__main__":
    unittest.main()
