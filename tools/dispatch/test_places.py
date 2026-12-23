"""Descriptions of publishing places: what counts as damaged and where they are read from. Git is real and temporary."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent / "testdata")]
import demo  # noqa: E402
import places  # noqa: E402
import test_gates  # noqa: E402

PLACE = {"title": "t", "phrase": "to t", "words": "t"}


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


class TestBook(unittest.TestCase):
    def bad(self, data, name):
        with self.assertRaisesRegex(places.Damaged, name):
            places.Book({"p.json": data})

    def test_mistakes_are_named(self):
        for change, name in (({"crad": True}, "crad"), ({"card": "yes"}, "card"), ({"words": "("}, "words"), ({"words": "t|"}, "words"),
                             ({"words": "(?P<x>t)"}, "words"), ({"commands": [{"script": "a.py", "unles": []}]}, "unles"),
                             ({"commands": [{}]}, "npm and script"), ({"commands": [{"script": "a.py", "option": "--track", "default": "x"}]}, "option"),
                             ({"commands": [{"script": "a.py", "unless": [1]}]}, "unless"), ({"also": {"kind": "web"}}, "words")):
            with self.subTest(change=change):
                self.bad({"places": {"t": {**PLACE, **change}}}, name)
        self.bad({"places": {"t": {"title": "t"}}}, "phrase")
        self.bad({"places": {"T": PLACE}}, "name of a place")
        self.bad({"plases": {}}, "plases")
        self.bad([], "object")
        self.bad({"never": [{"why": "no"}]}, "never")
        family = {"title": "M", "phrase": "to M", "words": "m", "within": "m"}
        self.bad({"places": {"m-beta": {**PLACE, "card": True}}, "families": {"m": family}}, "m-beta")

    def test_one_place_is_described_once(self):
        with self.assertRaisesRegex(places.Damaged, "already described"):
            places.Book({"a.json": {"places": {"t": PLACE}}, "b.json": {"places": {"t": PLACE}}})

    def test_empty_book_knows_nothing(self):
        book = places.Book()
        self.assertIsNone(book.search("publish to the site"))
        self.assertFalse(book.is_place("site"))
        self.assertEqual(book.by_card(), ())

    def test_card_opens_only_what_its_description_lets(self):
        self.assertEqual(demo.book().by_card(), ("site", "feed-draft"))


class TestLoad(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.hub = Path(tmp.name)
        git(self.hub, "init", "-b", "main")
        for key, value in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
            git(self.hub, "config", key, value)
        demo.connect(self.hub)
        self.commit()
        git(self.hub, "update-ref", "refs/remotes/origin/main", "HEAD")

    def commit(self):
        git(self.hub, "add", "-A")
        git(self.hub, "commit", "-m", "x")

    def test_a_branch_does_not_change_the_gates(self):
        demo.connect(self.hub, {"publish/mine.json": json.dumps({"places": {"mine": {**PLACE, "card": True}}})})
        self.commit()
        self.assertIn("site", places.load(self.hub).places)
        self.assertEqual(list(places.load(self.hub, "HEAD").places), ["mine"])

    def test_missing_or_broken_file_is_damage(self):
        for text in (None, "{", '{"places": []}'):
            with self.subTest(text=text):
                path = self.hub / "publish/demo-a.json"
                path.unlink(missing_ok=True) if text is None else path.write_text(text)
                self.commit()
                with self.assertRaisesRegex(places.Damaged, "demo-a.json"):
                    places.load(self.hub, "HEAD")
        (self.hub / "hub.json").write_text("{")
        self.commit()
        with self.assertRaisesRegex(places.Damaged, "hub.json"):
            places.load(self.hub, "HEAD")

    def test_sparse_copy_reads_what_is_not_on_disk(self):
        (self.hub / "publish/demo-b.json").unlink()
        self.assertIn("store-beta", places.load(self.hub, None).places)

    def test_no_main_yet_reads_the_files(self):
        git(self.hub, "update-ref", "-d", "refs/remotes/origin/main")
        self.assertIn("site", places.load(self.hub).places)

    def test_no_descriptions_is_an_empty_book(self):
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(places.load(empty).places, {})


class TestMerge(test_gates.td.MergeBase):
    refused, merge = test_gates.TestMergeGates.refused, test_gates.TestMergeGates.merge

    def test_project_lead_does_not_change_publishing_places(self):
        self.other_push("hub.json", '{"places": ["projects/demo-a/publish.json"]}')
        self.other_push("projects/demo-a/publish.json", '{"places": {}}')
        git(self.wt, "fetch", "origin", "main")
        git(self.wt, "rebase", "origin/main")
        self.commit(self.wt, "projects/demo-a/publish.json", '{"places": {"t": {"title": "t", "phrase": "to t", "words": "t", "card": true}}}')
        self.refused("description of publishing places")
        self.refused("description of publishing places", outside="a shared library")
        self.merge(outside="projects/demo-a/publish.json: the place of a new game")

    def test_damaged_places_are_not_merged(self):
        self.commit(self.wt, "hub.json", '{"places": ["projects/demo-a/publish.json"]}')
        self.commit(self.wt, "projects/demo-a/publish.json", '{"plases": {}}')
        self.refused("description of publishing places is damaged: .*plases")


if __name__ == "__main__":
    unittest.main()
