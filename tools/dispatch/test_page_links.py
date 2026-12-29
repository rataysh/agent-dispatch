"""Links on the live page: an address in any text can be pressed, a card has several named links, and a text of an agent never becomes anything else."""
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import live_page  # noqa: E402
import page_artifact  # noqa: E402
import page_words  # noqa: E402
from test_live_page import PageBase  # noqa: E402

A = "https://page.example/artifact/one"
# a text → the addresses in it; the page and the code read them by one rule
CASES = {
    f"yes after a try (the page {A})": [A], f"look at {A}.": [A], f"{A}, then answer": [A], f"[the page]({A}), {A}?!": [A, A], f"«{A}»": [A], f"**{A}**": [A], f"“{A}”": [A],
    "https://en.example/wiki/Fox_(animal)": ["https://en.example/wiki/Fox_(animal)"], "(https://en.example/Fox_(animal)).": ["https://en.example/Fox_(animal)"],
    "(http://a.example/x).Then": ["http://a.example/x"], "https://a.example/?q=1,2&b=[3]#top;": ["https://a.example/?q=1,2&b=[3]#top"], "https://a.example/v_": ["https://a.example/v_"],
    "HTTPS://A.example/x": ["HTTPS://A.example/x"], "http://127.0.0.1:8377/x": ["http://127.0.0.1:8377/x"], "https://a.example/%D1%8F": ["https://a.example/%D1%8F"],
    "javascript:alert(1)": [], "javascript:alert('https://)": [], "ftp://a.example file:///etc data:text/html,x //a.example www.a.example": [], "https://": [], "https:" + "//.": [], "": [],
    'https://a.example/"onmouseover="alert(1)': ["https://a.example/"], "https://a.example/<script>alert(1)</script>": ["https://a.example/"],
}
DOM = """
const node = tag => ({ tag, kids: [], append(...more) { this.kids.push(...more); }, replaceChildren(...more) { this.kids = more; }, setAttribute() {}, classList: { toggle() {} } });
const known = { still: { textContent: STILL }, main: node("main") };
globalThis.document = { createElement: node, getElementById: id => known[id] ||= node(id), documentElement: {}, body: node("body") };
const tell = it => typeof it === "string" ? it : it.tag === "a" ? { a: it.kids.join(""), href: it.href, target: it.target, rel: it.rel } : { [it.className || it.tag]: it.textContent ?? it.kids.map(tell) };
"""


def links(tree) -> list[dict]:
    if isinstance(tree, dict) and "href" in tree:
        return [tree]
    return [x for part in (tree.values() if isinstance(tree, dict) else tree if isinstance(tree, list) else ()) for x in links(part)]


def text(tree) -> str:
    return tree if isinstance(tree, str) else tree["a"] if isinstance(tree, dict) and "href" in tree else "".join(text(x) for x in (tree.values() if isinstance(tree, dict) else tree))


@unittest.skipUnless(shutil.which("node"), "the page's own script is run by node")
class TestThePage(PageBase):
    def draw(self, **view) -> list:
        """The script of the page as it is, over the data of a view: what it puts on the page."""
        data = {**self.view(), **view}
        script = re.search(r"<script>(.*?)</script>", page_artifact.page(data), re.S)[1]
        done = subprocess.run(["node", "-"], input=DOM.replace("STILL", json.dumps(json.dumps(data))) + script + "\nconsole.log(JSON.stringify(known.main.kids.map(tell)));", capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_an_address_in_a_text_is_a_link_and_the_text_stays_whole(self):
        drawn = self.draw(next=list(CASES))[-1]
        rows = [li["li"][0] for li in next(iter(drawn.values()))[-1]["card list"]]
        self.assertEqual(len(rows), len(CASES))
        for row, (said, want) in zip(rows, CASES.items()):
            with self.subTest(said=said):
                self.assertEqual(([x["a"] for x in links(row)], text(row)), (want, said))
                for x in links(row):
                    self.assertRegex(x["href"], r"^https?://[^\s\"<>]+$")
                    self.assertEqual((x["target"], x["rel"]), ("_blank", "noopener noreferrer"))

    def test_every_text_of_a_card_and_of_the_work_but_not_the_copied_one(self):
        self.ask()
        page_words.note(self.paths, "1", title=f"T {A}/t", why=f"w {A}/w", about=f"a {A}/a", advice=f"r {A}/r", link=[f"Snake {A}/1", f"Tetris {A}/2"])
        page_words.note(self.paths, self.rid, title=f"R {A}/run", about=f"x {A}/about")
        view = self.view()
        work = [{**view["working"][0], "matters": [{"id": "7", "title": f"m {A}/m"}]}] if view["working"] else [{"id": "r", "project": "p", "title": f"R {A}/run", "about": f"x {A}/about", "since": None, "how": "works", "matters": [{"id": "7", "title": f"m {A}/m"}]}]
        drawn = self.draw(working=work)
        self.assertEqual([(x["a"], x["href"]) for x in links(drawn)],
                         [(f"{A}/{x}", f"{A}/{x}") for x in "twa"] + [("Snake", f"{A}/1"), ("Tetris", f"{A}/2")] + [(f"{A}/{x}", f"{A}/{x}") for x in ("r", "run", "about", "m")])
        card = next(iter(drawn[1].values()))[1]["card"]  # the first is the line about the computer
        self.assertEqual([x["copy"] for x in card if "copy" in x], [f"1 · T {A}/t: go"], "plain text, no link inside")

    def test_a_link_of_a_card_is_only_http(self):
        self.ask()
        card = self.view()["waiting"][0]
        for bad in ("javascript:alert(1)", "data:text/html,x", "//a.example", "x", ""):
            self.assertEqual(links(self.draw(waiting=[{**card, "links": [{"name": "Snake", "url": bad}]}])), [], bad)


class TestLinksOfACard(PageBase):
    GAMES = [f"Game {i} https://games.example/{i}" for i in range(5)]
    RATE = {"kind": "rate", "title": "Five new games", "why": "They go to the site next", "about": "Play each"}

    def test_the_code_reads_addresses_as_the_page_does(self):
        for said, want in CASES.items():
            with self.subTest(said=said):
                self.assertEqual(live_page.addresses(said), want)

    def test_five_games_five_links(self):
        page_words.note(self.paths, "games", **self.RATE, link=self.GAMES)
        it = self.view()["waiting"][0]
        self.assertEqual(it["links"], [{"name": f"Game {i}", "url": f"https://games.example/{i}"} for i in range(5)])
        self.assertEqual(it["link"], "https://games.example/0")
        page_words.note(self.paths, "games", about="Play two of them")
        self.assertEqual(len(self.view()["waiting"][0]["links"]), 5)
        page_words.note(self.paths, "games", link=["https://games.example/all"])
        self.assertEqual(self.view()["waiting"][0]["links"], [{"name": "", "url": "https://games.example/all"}])

    def test_what_is_refused(self):
        for bad, why in ((["https://a.example/1", "Two https://a.example/2"], "one has no name"), (["A https://a.example/1", "A https://a.example/2"], "same name"), (["A https://a.example/1", "B https://a.example/1"], "same address"),
                         (["A javascript:alert(1)"], "a whole address"), (["https://a.example/1 A"], "a whole address"), (["A (https://a.example/1)"], "a whole address"), ([f"{i} https://a.example/{i}" for i in range(9)], "8 at most"),
                         (["x" * 41 + " https://a.example/1"], "40 at most"), ([""], "--link is needed")):
            with self.subTest(bad=bad), self.assertRaisesRegex(core.DispatchError, why):
                page_words.note(self.paths, "games", **self.RATE, link=bad)

    def test_the_same_links_are_the_same_card(self):
        page_words.note(self.paths, "games", **self.RATE, link=self.GAMES)
        page_words.note(self.paths, "one", **{**self.RATE, "title": "The first one again"}, link="https://games.example/0")
        with self.assertRaisesRegex(core.DispatchError, "already has this: games"):
            page_words.note(self.paths, "again", **{**self.RATE, "title": "Something else"}, link=self.GAMES[::-1])

    def test_a_question_gets_its_only_address_as_the_link(self):
        for said, title, want in ((f"merge the races · yes / no · yes after a try (the page {A})", "merge the races", [A]), (f"rate the samples ({A}) · fine / redo · fine", "rate the samples", [A]),
                                  (f"rate {A}/1 and {A}/2 · fine / redo · fine", f"rate {A}/1 and {A}/2", []), ("merge the races · yes / no · yes", "merge the races", [])):
            with self.subTest(said=said):
                self.ask(said)
                it = self.view()["waiting"][0]
                self.assertEqual((it["title"], [x["url"] for x in it["links"]]), (title, want))

    def test_a_card_written_before_keeps_its_link(self):
        core.write_json(live_page.folder(self.paths) / "words.json", {"notes": {"old": {"title": "Drafts", "free": True, "kind": "rate", "why": "w", "link": A}, "bad": {"title": "T", "free": True, "links": [1, {"name": 1, "url": A}, {"name": "x"}]}}})
        self.assertEqual({it["id"]: it["links"] for it in self.view()["waiting"]}, {"old": [{"name": "", "url": A}], "bad": []})
        page_words.note(self.paths, "old", about="a")
        self.assertEqual(live_page.words(self.paths)["notes"]["old"]["links"], [{"name": "", "url": A}])

    def test_an_address_is_not_taken_for_the_code_of_a_commit(self):
        page_words.note(self.paths, "x", kind="do", title="Look", why="See https://a.example/8f0e641a4c", about="a")
        with self.assertRaisesRegex(core.DispatchError, "says nothing to the person"):
            page_words.note(self.paths, "y", kind="do", title="Other", why="See 8f0e641a4c", about="a")


if __name__ == "__main__":
    unittest.main()
