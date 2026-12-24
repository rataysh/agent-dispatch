"""The copy of the board on claude.ai: what is in the file, and that nobody has to remember it is behind."""
import json
import re
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import live_page  # noqa: E402
import page_artifact  # noqa: E402
import page_mode  # noqa: E402
import page_server  # noqa: E402
import page_settings  # noqa: E402
import page_words  # noqa: E402
from test_live_page import PageBase  # noqa: E402

SITE = page_artifact.SITES[0]
LINK = f"https://{SITE}/artifact/0a1b"


class TestArtifact(PageBase):
    def setUp(self):
        super().setUp()
        for what, name, value in ((page_server, "ensure", lambda paths: None), (page_server, "serves", lambda *a: True), (page_mode, "answers", lambda data: True), (page_mode.time, "sleep", lambda s: None)):
            patch = mock.patch.object(what, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.file = live_page.folder(self.paths) / page_artifact.FILE

    def say(self, **how):
        return "\n".join(page_mode.command(self.paths, sh=self.sh, **how))

    def behind(self):
        return bool(page_artifact.status(self.sh, self.paths))

    def test_from_the_switch_to_the_page_and_back(self):
        self.assertFalse(self.behind(), "local: nothing to publish")
        said = self.say(mode="artifact")
        for part in (str(self.file), "as a new page", "costs tokens", "texts of the tasks go to claude.ai"):
            self.assertIn(part, said)
        self.assertTrue(self.behind())
        self.assertIn(LINK, self.say(published=LINK))
        self.assertFalse(self.behind())
        self.assertIn("up to date", self.say())
        page_words.steps(self.paths, ["Release the shop"])
        self.assertTrue(self.behind())
        self.assertIn(f"not a new one: {LINK}", self.say())
        self.assertTrue(self.behind(), "a file is made, not published")
        self.say(published=LINK)
        self.assertRegex(self.say(mode="local"), f"stays online as it was: {LINK}")
        self.assertFalse(self.behind())
        self.say(published="off")
        self.assertFalse(self.file.exists())

    def test_only_a_link_of_claude_ai_and_only_after_a_file(self):
        self.assertRaises(core.DispatchError, self.say, published=LINK)
        self.say(mode="artifact")
        for bad in ("done", "https://evil.example/claude.ai/x", "https://claude.ai.evil.example/x", f"http://{SITE}/x", f"https://{SITE}", LINK + "?a=1", LINK + "\n", " " + LINK):
            self.assertRaises(core.DispatchError, self.say, published=bad)

    def test_codex_is_refused_and_a_later_codex_hears_it(self):
        core.write_dispatcher(self.paths, "me", program="codex")
        with self.assertRaisesRegex(core.DispatchError, "Codex cannot publish"):
            self.say(mode="artifact")
        self.assertEqual(page_settings.settings(self.paths)["mode"], "local")
        core.write_dispatcher(self.paths, "me")
        self.say(mode="artifact")
        core.write_dispatcher(self.paths, "me", program="codex")
        self.assertIn("not updated any more", self.say())
        self.assertIn("not updated any more", page_artifact.status(self.sh, self.paths)[0])
        self.assertEqual(page_artifact.remind(self.paths, core.snapshot(self.sh), {}, 1e10), [])

    def test_the_file_holds_the_board_and_neither_the_secret_nor_a_way_out_of_the_data(self):
        evil = "</script><script>alert(1)</script>"
        page_words.steps(self.paths, [evil, "{{still}} {{nonce}}"])
        self.say(mode="artifact")
        text = self.file.read_text()
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(evil, text)
        self.assertNotIn(page_settings.settings(self.paths)["key"], text)
        self.assertNotIn("nonce=", text)
        self.assertTrue(text.startswith("<!doctype html>"))
        data = json.loads(re.search(r'<script type="application/json" id="still">(.*?)</script>', text, re.S)[1])
        self.assertEqual((data["next"][0], data["closed"]), (evil, []))

    def test_time_and_pauses_are_not_a_change(self):
        now, snap = time.time(), core.snapshot(self.sh)
        same = lambda: page_artifact.print_of(page_artifact.shown(self.paths, core.snapshot(self.sh), now + 5000))  # noqa: E731
        first = page_artifact.print_of(page_artifact.shown(self.paths, snap, now))
        self.write_status(self.rid, state="idle")
        self.assertEqual(same(), first)
        self.sh.terminals = []
        self.assertNotEqual(same(), first, "it has stopped")

    def test_the_watcher_reminds_once_when_it_has_settled(self):
        snap, seen, says = core.snapshot(self.sh), {}, []
        remind = lambda at: says.append(bool(page_artifact.remind(self.paths, snap, seen, at)))  # noqa: E731
        remind(1000)
        self.assertEqual(seen, {}, "another mode")
        self.say(mode="artifact")
        [remind(at) for at in (10000, 10060, 10130, 10150, 20000)]
        self.assertEqual(says, [False, False, False, True, False, False])
        page_words.steps(self.paths, ["one"])
        says.clear()
        [remind(at) for at in (20010, 20200)]
        self.say()
        self.say(published=LINK)
        remind(20210)
        page_words.steps(self.paths, ["two"])
        [remind(at) for at in (20220, 20400, 20900)]
        self.assertEqual(says, [False, True, False, False, False, True], "the next one not sooner than ten minutes after")

    def test_words_of_the_copy_are_asked_for_only_in_its_mode(self):
        english = json.loads(live_page.ENGLISH.read_text())
        core.write_json(live_page.folder(self.paths) / "labels.json", {k: "x" for k in english if not k.startswith("still")})
        self.assertNotIn("not translated", "\n".join(page_words.to_mend(self.paths)))
        self.say(mode="artifact")
        self.assertIn("5 words", "\n".join(page_words.to_mend(self.paths)))


if __name__ == "__main__":
    unittest.main()
