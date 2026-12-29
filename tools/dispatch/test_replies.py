"""An answer copied from the page takes its card off, whatever the dispatcher remembers, and is kept until something came of it."""
import json
import os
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
import page_words  # noqa: E402
import replies  # noqa: E402
from test_live_page import PageBase  # noqa: E402

HOOK = Path(__file__).resolve().parents[2] / ".claude/hooks/card-answer.py"
PLAY, MAC = "The bakery game: play the first four shifts", "Trying the «second computer» on your own Mac"
# the two messages of 25.12.2026 after which the card stayed, in English, with their signs and spaces
FIRST = f"«{PLAY}»: \nPlayed all three levels, fun. An agent may take the result over. We could publish, but one more round of improvements first."
SECOND = f".«{MAC}»: drop it , not a blocker for now.\n«{PLAY}»:  I gave feedback already, why is the card still on the board? (not the first time)"


class RepliesBase(PageBase):
    def setUp(self):
        super().setUp()
        for key, title in (("bakery", PLAY), ("second-mac", MAC)):
            page_words.note(self.paths, key, kind="decide", title=title, why="w", about="a", answer="")

    def ids(self):
        return [it["id"] for it in self.view()["waiting"]]

    def say(self, text):
        return [(it["key"], it["words"]) for it in replies.take(self.paths, text)]


class TestAnswer(RepliesBase):
    def test_the_message_that_left_the_card_on_the_board(self):
        self.say(FIRST)
        self.assertEqual(self.ids(), ["second-mac"])
        self.say(SECOND)
        self.assertEqual(self.ids(), [])
        kept = {a["key"]: a["words"] for a in replies.pending(self.paths)}
        self.assertEqual(kept["second-mac"], "drop it , not a blocker for now.")
        self.assertRegex(kept["bakery"], r"(?s)^Played all.*improvements first\.\nI gave feedback already.*time\)$", "the second message does not wipe the first")

    def test_several_answers_and_what_may_stand_before_a_heading(self):
        a, b = f"«{PLAY}»:", f"«{MAC}»:"
        both = [("bakery", "yes"), ("second-mac", "no")]
        for text in (f"{a} yes\n{b} no", f"{a} yes {b} no", f"  . {a} yes\r\n\n - {b} no\n", f"1. {a}\nyes\n2. {b}\nno", f"Hello!\n{a} yes\n{b} no", f"<pasted_content id=\"1\">{a}</pasted_content> yes\n{b} no",
                     f"{a.replace(' ', chr(160))} yes\n{b} no"):
            with self.subTest(text=text):
                self.assertEqual(replies.found(text, {"bakery": a, "second-mac": b}), both)

    def test_talk_about_a_card_is_no_answer(self):
        for text in (f"why is «{PLAY}»: still on the board?", f"\"{PLAY}\": I gave feedback already", f"> «{PLAY}»: yes", f"\"«{PLAY}»: yes\" is what I sent", f"«{PLAY}»", f"«{PLAY}»: \n", f"«{PLAY}» is a good game",
                     f"{PLAY}: yes", "«Another card»: yes", "", f"<agent-message from=\"x\">\n«{PLAY}»: yes</agent-message>"):
            with self.subTest(text=text):
                self.assertEqual(self.say(text), [])
        self.assertEqual(self.ids(), ["bakery", "second-mac"])
        self.assertEqual(replies.pending(self.paths), [])

    def test_the_longest_title_wins_and_a_question_mark_ends_a_heading(self):
        heads = {"a": "«Print»:", "b": "«Print»: two» or three»:", "c": "«Blue?»", "7": "7 · Print:"}
        self.assertEqual(replies.found("«Print»: two» or three»: yes", heads), [("b", "yes")])
        self.assertEqual(replies.found("«Blue?» yes\n7 · Print: go", heads), [("c", "yes"), ("7", "go")])
        self.assertEqual(replies.found("17 · Print: go", heads), [])

    def test_a_question_with_a_number_stays_until_the_words_are_passed_on(self):
        self.ask()
        page_words.note(self.paths, "1", title="The new version", why="w", about="a")
        self.assertEqual(self.say("1 · The new version: yes, publish"), [("1", "yes, publish")])
        self.assertIn("1", self.ids(), "the agent has not got the answer yet")
        self.assertIn('dispatch answer 1 "<their words>"', "\n".join(replies.lines(self.paths)))
        core.cmd_answer(self.sh, self.paths, 1, "yes, publish")
        self.assertEqual(replies.pending(self.paths), [])


class TestOutcome(RepliesBase):
    def setUp(self):
        super().setUp()
        self.say(FIRST)

    def wakes(self, now, seen):
        return [e for e in core.detect_events(self.paths, None, seen, now) if "bakery" in e]

    def test_without_one_it_is_named_and_a_new_run_must_say_what_it_is_for(self):
        for out in ("\n".join(core.cmd_status(self.sh, self.paths)), "\n".join(core.cmd_inbox(self.paths))):
            self.assertIn("Played all three levels", out)
        with self.assertRaisesRegex(core.DispatchError, "bakery"):
            matters.chosen(self.paths, "demo-a", [])
        self.assertEqual(matters.chosen(self.paths, "demo-a", ["none"]), [])

    def test_a_run_takes_it(self):
        matters.take(self.paths, self.rid, matters.chosen(self.paths, "demo-a", ["bakery"]))
        self.assertEqual((replies.pending(self.paths), self.ids()), ([], ["second-mac"]))
        self.assertEqual(self.view()["working"][0]["matters"], [{"id": "bakery", "title": PLAY}])

    def test_a_run_that_goes_on_takes_it(self):
        matters.move(self.paths, "bakery", self.rid)
        self.assertEqual((replies.pending(self.paths), self.ids()), ([], ["second-mac"]))

    def test_done_or_no_answer_or_written_anew(self):
        page_words.note(self.paths, "bakery", drop=True)
        self.assertEqual((replies.pending(self.paths), self.ids()), ([], ["second-mac"]))
        self.say(f"«{MAC}»: and what does it cost?")
        self.assertEqual(self.ids(), [])
        replies.back(self.paths, "second-mac")
        self.assertEqual((replies.pending(self.paths), self.ids()), ([], ["second-mac"]))
        self.say(f"«{MAC}»: and what does it cost?")
        page_words.note(self.paths, "second-mac", about="It costs nothing. A yes: it begins")
        card = self.view()["waiting"][0]
        self.assertEqual((replies.pending(self.paths), card["title"], card["about"]), ([], MAC, "It costs nothing. A yes: it begins"))
        with self.assertRaises(core.DispatchError):
            replies.back(self.paths, "second-mac")

    def test_the_dispatcher_is_woken_after_its_turn_and_not_during_it(self):
        seen, now = {}, time.time()
        self.assertEqual(self.wakes(now + 30, seen), [], "it is at work on the message")
        replies.turn_over(self.paths, now + 40)
        self.assertEqual(len(self.wakes(now + 50, seen)), 1)
        self.assertEqual(self.wakes(now + 70, seen), [])
        self.assertEqual(len(self.wakes(now + 50 + replies.AGAIN, seen)), 1)
        page_words.note(self.paths, "bakery", drop=True)
        self.assertEqual(self.wakes(now + 9 * replies.AGAIN, seen), [])

    def test_a_turn_nobody_ended(self):
        self.assertEqual(len(self.wakes(time.time() + replies.NO_TURN + 1, {})), 1)

    def test_the_watcher_of_the_chat_marks_the_end_of_the_turn(self):
        core.write_dispatcher(self.paths, "S1")
        with mock.patch.object(core, "take_watch_lock", return_value=None):  # one already stands
            core.cmd_watch(self.sh, self.paths, session="S2")
            self.assertFalse((self.paths.state / "page/turn.json").exists())
            core.cmd_watch(self.sh, self.paths, session="S1")
        self.assertEqual(len(self.wakes(time.time() + 1, {})), 1)


class TestInbox(RepliesBase):
    def test_a_card_without_a_number_is_there(self):
        out = core.cmd_inbox(self.paths)
        self.assertEqual(out, ["## Waiting for you (2)", f"**bakery** · decide · {PLAY}", f"**second-mac** · decide · {MAC}"])
        self.ask()
        self.assertEqual(core.cmd_inbox(self.paths)[0], "## Waiting for you (3)")


class TestHook(RepliesBase):
    def hook(self, session="S1", prompt=FIRST, **env):
        core.write_dispatcher(self.paths, "S1")
        clean = {k: v for k, v in os.environ.items() if not k.startswith("UML_")} | {"UML_STATE": str(self.paths.state)} | env
        text = prompt if prompt == "{" else json.dumps({"session_id": session, "prompt": prompt})
        done = subprocess.run([sys.executable, "-B", str(HOOK)], input=text, capture_output=True, text=True, env=clean, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_only_the_chat_of_the_dispatcher(self):
        for said in (self.hook("S2"), self.hook(UML_ROLE="lead"), self.hook(prompt="{"), self.hook(prompt="an ordinary message")):
            self.assertEqual(said, "")
        self.assertEqual(len(self.ids()), 2)
        said = json.loads(self.hook())["hookSpecificOutput"]
        self.assertEqual(said["hookEventName"], "UserPromptSubmit")
        self.assertIn("--for bakery", said["additionalContext"])
        self.assertEqual(self.ids(), ["second-mac"])

    def test_a_failure_is_told(self):
        core.write_json(self.paths.asks, {"items": 5})
        self.assertIn("were not compared", self.hook())

    def test_both_settings_have_it(self):
        root = HOOK.parents[2]
        for path in (root / ".claude/settings.json", root / "tools/dispatch/chat-settings.json"):
            self.assertIn("card-answer.py", json.dumps(json.loads(path.read_text())["hooks"]["UserPromptSubmit"]))



if __name__ == "__main__":
    unittest.main()
