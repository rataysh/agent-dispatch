"""The format of chats: copies, subagents, the owner's words, secrets."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from retro_testkit import COPIES, LEAD, LEAD_WORDS, MAIN, Base, Log

import chats as ch
import spend
from redact import quote, redact


class Reading(Base):
    def test_only_workshop_folders(self):
        for folder in (MAIN, MAIN + "--claude-worktrees-x", LEAD.format("demo-b-1215-120000")):
            self.save(Log().owner(0, "hello"), folder, folder[-8:])
        for folder in (ch.folder_name(Path.home() / "code/predict"), MAIN + "-2", COPIES + "-probe-a"):
            self.save(Log().owner(0, "not ours"), folder, "ffffffff")
        texts = [e.text for c in self.load() for e in c.events]
        self.assertEqual(texts, ["hello"] * 3)

    def test_a_project_next_door_with_a_longer_name_is_not_ours(self):
        with tempfile.TemporaryDirectory() as tmp:
            hub = Path(tmp).resolve() / "my-hub"
            for name in ("my-hub", "my-hub-tools", "copies/a", "copies/a-b"):
                (hub.parent / name).mkdir(parents=True)
            with mock.patch.object(ch.workshop, "main_copy", return_value=hub), mock.patch.object(ch.workshop, "copies_dirs", return_value=[hub.parent / "copies/a"]):
                base = hub.parent / "chats"
                names = {n: ch.folder_name(hub.parent / n) for n in ("my-hub", "my-hub/tools/x", "my-hub-tools", "my-hub-tools/x", "copies/a/run-1", "copies/a-b/run-1")}
                for n in names.values():
                    (base / n).mkdir(parents=True, exist_ok=True)
                self.assertEqual({Path(d).name for d in ch.workshop_dirs(str(base))}, {names["my-hub"], names["copies/a/run-1"], names["my-hub/tools/x"]} - {names["my-hub-tools/x"]})

    def test_answer_repeated_in_rows_is_billed_once(self):
        usage = {"input_tokens": 10, "cache_creation_input_tokens": 90, "cache_read_input_tokens": 500, "output_tokens": 5}
        log = Log().call(0, "a", "ls", mid="m1", usage=usage).call(1, "b", "ls", mid="m1", usage={**usage, "output_tokens": 40})
        self.save(log)
        copy = Log()                    # the chat continued in another file repeats the same response
        copy.call(0, "a", "ls", mid="m1", usage=usage)
        self.save(copy, name="bbbbbbbb-2")
        total = {"new": 0, "reread": 0, "out": 0}
        for c in self.load():
            for k, v in c.tokens().items():
                total[k] += v
        self.assertEqual(total, {"new": 100, "reread": 500, "out": 40})

    def test_copied_rows_count_once(self):
        log = Log().owner(0, "one request")
        self.save(log)
        self.save(log, name="bbbbbbbb-2")
        self.assertEqual(sum(len(c.events) for c in self.load()), 1)

    def test_subagent_belongs_to_its_chat_and_has_no_owner(self):
        self.save(Log().owner(0, "do it"))
        self.save(Log().owner(1, "You are a worker, this is not what I asked").run(2, 1, "x", "ls"), sub="cccccccccc")
        main, sub = sorted(self.load(), key=lambda c: c.sub)
        self.assertEqual((sub.root, sub.key), (main.root, "aaaaaaaa/cccccccc"))
        self.assertNotIn("owner", [e.kind for e in sub.events])
        self.assertEqual(spend.group_spend([main, sub])[0].subs, 1)

    def test_period_is_by_row_time(self):
        self.save(Log().owner(-9 * 86400, "long ago").owner(0, "now"))     # the file is fresh, its first record is old
        self.assertEqual([e.text for c in self.load() for e in c.events], ["now"])

    def test_broken_rows_do_not_stop(self):
        path = self.save(Log().owner(0, "words"))
        with open(path, "a", encoding="utf-8") as fh:
            fh.write('{"timestamp": "2026-12-15T12:\n[1, "timestamp"]\n"timestamp"\n')
        self.assertEqual(len(self.load()[0].events), 1)


class OwnerWords(Base):
    def kinds(self, log, folder=MAIN):
        self.save(log, folder)
        return [(e.kind, e.text) for c in self.load() for e in c.events]

    def test_service_messages_are_not_owner(self):
        log = (Log().user(0, "You are the worker of this task, why is it wrong")
               .user(1, "This session is being continued from a previous conversation", isCompactSummary=True)
               .owner(2, "<system-reminder>\nLinked sessions now</system-reminder>")
               .owner(3, "<command-name>/compact</command-name>")
               .row(4, type="user", origin={"kind": "task-notification"}, message={"content": "<task-notification>again</task-notification>"})
               .row(5, type="user", origin={"kind": "peer"}, message={"content": "from another agent"})
               .owner(6, "a reminder", isMeta=True)
               .owner(7, "<system-reminder>date</system-reminder> My word <pasted_content id=\"1\">log</pasted_content id=\"1\">"))
        self.assertEqual(self.kinds(log), [("owner", "My word [paste]")])

    def test_lead_chat_hears_dispatcher_not_owner(self):
        log = Log().owner(0, LEAD_WORDS + " /x/brief.md. Read it").owner(50, "The owner answered: not what I asked, redo it")
        self.assertEqual(self.kinds(log, LEAD.format("demo-b-1215-120000")), [("dispatcher", "The owner answered: not what I asked, redo it")])

    def test_queued_message_counts_once(self):
        log = Log().row(0, type="attachment", attachment={"type": "queued_command", "origin": {"kind": "human"}, "prompt": "stop"})
        log.owner(5, "stop")
        self.assertEqual(self.kinds(log), [("owner", "stop")])

    def test_free_answer_is_owner_words_and_choice_is_not(self):
        q = {"questions": [{"options": [{"label": "Yes (recommended)"}]}]}
        log = Log().call(0, "q", "?", "AskUserQuestion").result(9, "q", **q, answers={"a": "Yes (recommended)", "b": "show me first"})
        self.assertIn(("owner", "show me first"), self.kinds(log))
        self.assertEqual(sum(k == "owner" for k, _ in self.kinds(log)), 1)


class Secrets(unittest.TestCase):
    def test_hidden(self):
        # the values are put together from pieces so that the hook does not take the test for a leak
        bad = ["sk-" + "ant-" + "a1B2" * 8, "gh" + "p_" + "Z9" * 18, "AK" + "IA" + "Q" * 16, "s3cr" + "etvalue99",
               "Aa1" * 14, "ivan" + "@" + "example.com", "+49 151 " + "2345 6789", "qwerty" + "12345"]
        text = (f"{bad[0]} {bad[1]} {bad[2]} client_secret={bad[3]} blob {bad[4]} {bad[5]} {bad[6]} --password {bad[7]} "
                f"-----BEGIN PRIVATE" + f" KEY-----\nabc\n{bad[3]}")
        out = redact(text)
        for b in bad:
            self.assertNotIn(b, out)

    def test_half_of_key_does_not_survive_cut(self):
        key = "sk-" + "a1B2" * 12
        for limit in range(5, 40):
            self.assertNotIn("a1B2", quote("key " + key, limit))

    def test_plain_text_stays(self):
        text = "tokens 52000, session " + "1a2b3c4d" + "-26c7-40fb-889c-" + "d552619c650f, 18.12 19:09, --days 7"
        self.assertEqual(redact(text), text)
        self.assertEqual(redact("/Users/" + "ivan/Documents"), "~/Documents")


if __name__ == "__main__":
    unittest.main()
