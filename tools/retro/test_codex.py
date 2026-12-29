"""Chats of Codex and starts of leads in any language."""
import json
import os
import unittest

from retro_testkit import COPIES, LEAD, MAIN, T0, Base, Log, iso

import chats as ch
import spend


class Starts(Base):
    def only(self, log, folder):
        self.save(log, folder)
        found = [c for c in self.load() if c.folder == folder]
        self.assertEqual(len(found), 1)
        return found[0]

    def test_a_lead_is_known_by_the_words_and_by_the_path_of_its_brief(self):
        for i, (text, lead) in enumerate((("Your brief is in the file /x/briefs/demo-b-1215-120000.md. Read it whole.", True), ("Dein Auftrag steht in der Datei /old/state/briefs/demo-b-1215-120000.md. Lies ihn.", True),
                                          ("Compare /x/reports/demo-b-1215-120000.md with the page", False), ("Look at the folder briefs", False))):
            self.save(Log().owner(0, text).owner(5, "go on"), LEAD.format(f"demo-b-1215-12000{i}"), f"{i}aaaaaaa-1")
        self.assertEqual([c.lead for c in sorted(self.load(), key=lambda c: c.key)], [True, True, False, False])

    def test_the_owners_words_about_a_brief_stay_the_owners(self):
        about = "look at /x/briefs/demo-b-1215-120000.md and tell me why the agent stopped"
        for folder, first in ((MAIN, "fix the page"), (LEAD.format("demo-b-1215-120000"), "fix the page"), (MAIN, about)):
            chat = self.only(Log().owner(0, first).owner(5, about).owner(9, "no, that is wrong, redo it"), folder)
            self.assertEqual([e.kind for e in chat.events], ["owner"] * (2 if first == about else 3), (folder, first))
            self.assertFalse(chat.lead)

    def test_a_start_without_spaces_or_with_line_breaks(self):
        for i, text in enumerate(("\u8bf7\u9605\u8bfb/x/briefs/demo-b-1215-120000.md\u5e76\u6267\u884c", "Dein Auftrag:\n/x/briefs/demo-b-1215-120000.md\nLies ihn")):
            self.assertTrue(self.only(Log().owner(0, text).owner(5, "go on"), LEAD.format("demo-b-1215-120000")).lead, text)


class Codex(Base):
    def rollout(self, id_, rows, cwd=None, **meta):
        folder = os.path.join(self.base, "codex", "2026", "12", "15")
        os.makedirs(folder, exist_ok=True)
        cwd = cwd or str(ch.workshop.copies_dir() / "demo-b-1215-120000")
        rows = [("session_meta", {"id": id_, "cwd": cwd, "source": "cli", **meta}), *rows]
        with open(os.path.join(folder, f"rollout-2026-12-15T12-00-00-{id_}.jsonl"), "w", encoding="utf-8") as f:
            f.writelines(json.dumps({"timestamp": iso(i), "type": t, "payload": p}) + "\n" for i, (t, p) in enumerate(rows))

    def test_reading(self):
        person = {"type": "item_completed", "item": {"type": "UserMessage", "content": [{"type": "text", "text": "Your brief is in the file /x/briefs/demo-b-1215-120000.md. Read it."}]}}
        more = {"type": "item_completed", "item": {"type": "UserMessage", "content": [{"type": "text", "text": "Status?"}]}}
        use = {"response_id": "r1", "usage": {"input_tokens": 100, "cached_input_tokens": 70, "output_tokens": 5}}
        self.rollout("00000000-0000-7000-8000-00000000aaaa", [
            ("event_msg", person), ("response_item", {"type": "message", "role": "developer", "content": [{"text": "rules"}]}),
            ("response_item", {"type": "custom_tool_call", "name": "exec", "call_id": "c1", "input": "ls"}),
            ("response_item", {"type": "custom_tool_call_output", "call_id": "c1", "output": [{"type": "input_text", "text": '{"exit_code":2}'}]}),
            ("token_usage_record", use), ("token_usage_record", use), ("event_msg", more),
            ("response_item", {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Done"}]})])
        self.rollout("00000000-0000-7000-8000-00000000bbbb", [("event_msg", more)], source={"subagent": {"other": "guardian"}})
        self.rollout("00000000-0000-7000-8000-00000000cccc", [("token_usage_record", {**use, "response_id": "r2"})], parent_thread_id="00000000-0000-7000-8000-00000000aaaa")
        self.rollout("00000000-0000-7000-8000-00000000dddd", [("event_msg", more)], cwd="/somewhere/else")
        got = ch.load(self.base, T0 - 60, T0 + 60, of_codex=os.path.join(self.base, "codex"))
        main = next(c for c in got if not c.sub)
        self.assertEqual({c.key for c in got}, {"0000aaaa", "0000aaaa/0000cccc"})
        self.assertEqual([(e.kind, e.name, e.error) for e in main.events], [("call", "Bash", False), ("result", "", True), ("dispatcher", "", False), ("say", "", False)])
        self.assertEqual((main.lead, main.tokens()), (True, {"new": 30, "reread": 70, "out": 5}))
        row = spend.group_spend(got)[0]
        self.assertEqual((row.project, row.subs, row.new), ("demo-b", 1, 60))

    def test_a_question_about_a_brief_is_not_a_lead(self):
        for text, lead in (("Your brief is in the file /x/briefs/demo-b-1215-120000.md. Read it whole and do it.", True), ("look why ~/x/briefs/demo-b-1215-120000.md is empty?", False),
                           ("/x/briefs/demo-b-1215-120000.md", False), ("Dein Auftrag steht in /x/briefs/demo-b-1215-120000.md. " + "Lies ihn ganz. " * 15, True), ("Your brief is in the file /x/briefs/demo-b-1215-120000.md. " + "And much more is said here about what is wrong with it. " * 8, False)):
            self.assertEqual(bool(ch.BRIEF.match(text)), lead, text)


if __name__ == "__main__":
    unittest.main()
