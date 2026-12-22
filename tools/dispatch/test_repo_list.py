"""The list of repositories repos.json: defaults and a refusal for every typo."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import repos  # noqa: E402


class TestTable(unittest.TestCase):
    def parse(self, projects=None, **row):
        data = {"repos": {"toys": {"url": "u", **row}}, "projects": projects or {"game": {"repo": "toys"}}}
        return repos.parse(json.dumps(data), Path("/code"))

    def test_defaults(self):
        home = self.parse()["game"]
        self.assertEqual((home.clone, home.publish, home.where, home.card), (Path("/code/toys"), (), "repos/toys", "PROJECT.md"))
        home = self.parse({"game": {"repo": "toys", "folder": "a/game"}})["game"]
        self.assertEqual((home.where, home.card, home.inside("kit")), ("repos/toys/a/game", "a/game/PROJECT.md", "repos/toys/kit"))

    def test_mistakes_are_named_not_guessed(self):
        for why, call in (("only url", lambda: self.parse(merge="pull-request")),
                          ("clone", lambda: self.parse(clone="code/toys")), ("url is needed", lambda: repos.parse('{"repos": {"toys": {}}}', Path("/"))),
                          ("is not in repos", lambda: self.parse({"game": {"repo": "x"}})), ("hub is taken", lambda: self.parse({"hub": {"repo": "toys"}})),
                          ("is not allowed", lambda: self.parse({"game": {"repo": "toys", "folder": "../x"}})),
                          ("is not allowed", lambda: self.parse({"game": {"repo": "toys", "read": {"toys": ["/etc"]}}})),
                          ("read", lambda: self.parse({"game": {"repo": "toys", "read": {"nope": ["a"]}}})),
                          ("publish", lambda: self.parse({"game": {"repo": "toys", "publish": [1]}})),
                          ("repos.json", lambda: repos.parse("{", Path("/")))):
            with self.subTest(why=why), self.assertRaisesRegex(repos.Broken, why):
                call()


if __name__ == "__main__":
    unittest.main()
