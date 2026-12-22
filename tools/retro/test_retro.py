"""Moments and commands on invented chats."""
import json
import os
import unittest
from datetime import datetime

from retro_testkit import LEAD, LEAD_WORDS, T0, Base, Log

import fixes as fx
import moments
import page
import signs
import spend


class Finding(Base):
    def found(self, log, kind, **kw):
        self.save(log, **kw)
        return [m for m in moments.find(self.load()) if m.kind == kind]

    def test_wait_is_counted_once_for_parallel_calls(self):
        log = Log().call(0, "a", "npm test").call(1, "b", "x.png", "Read").result(601, "a").result(601, "b")
        (m,) = self.found(log, "wait")
        self.assertEqual((len(m.places), round(m.lost)), (1, 601))
        self.assertIn("did not fit", m.title)

    def test_lock_and_polling_are_named(self):
        lock = "L=media/perf.lock; until mkdir $L 2>/dev/null; do sleep 5; done; node shoot.mjs"
        poll = "until grep -q done log.txt; do sleep 5; done; tail -2 log.txt"
        work = "for i in 1 2; do [ -z x ] && break; sleep 10; done; node tools/perf.mjs"
        self.assertIn("lock", signs.waits(lock)[0])
        self.assertEqual(signs.waits(poll)[0], "waited")
        self.assertIsNone(signs.waits(work))        # a pause before its own work is not waiting

    def test_question_to_owner_is_not_a_wait(self):
        self.assertEqual(self.found(Log().run(0, 4000, "q", "?", name="AskUserQuestion"), "wait"), [])

    def test_hook_denial_with_what_came_next(self):
        log = Log().run(0, 1, "a", "git push --force", "PreToolUse:Bash hook error: [git-guard] not allowed", True).run(5, 1, "b", "git pull --rebase")
        (m,) = self.found(log, "refusal")
        self.assertIn("git-guard", m.title)
        self.assertIn("git pull --rebase", m.places[0].after)

    def test_wake_up_is_not_a_denial(self):
        self.assertIsNone(signs.stop_hook('"$D/tools/agent-hooks/wake.sh" 604800', "time to wake"))
        self.assertEqual(signs.stop_hook('python3 "$D/.claude/hooks/status-gate.py"', "The status is not accepted"), "status-gate")

    def test_same_error_in_two_chats_is_one_moment(self):
        tb = "Exit code 1\nTraceback (most recent call last):\n  File \"a.py\", line {}\nKeyError: 'x{}'"
        self.save(Log().run(0, 60, "a", "python3 tools/a.py", tb.format(3, 1), True).run(70, 5, "b", "python3 tools/a.py"))
        (m,) = self.found(Log().run(0, 60, "c", "python3 tools/a.py", tb.format(9, 2), True), "error", name="bbbbbbbb-2")
        self.assertEqual((m.chats, len(m.places), m.places[0].quote), (2, 2, "KeyError: 'x1'"))

    def test_empty_grep_is_not_an_error(self):
        self.assertEqual(self.found(Log().run(0, 1, "a", "grep x y", "Exit code 1", True), "error"), [])
        self.assertEqual(signs.error_line("Exit code 1\nerrors []\nnot ok 3 - tips over"), "not ok 3 - tips over")

    def test_series(self):
        log = Log()
        for i in range(3):
            log.run(i * 60, 10, f"e{i}", "node tools/shot.mjs", "Exit code 1\nError: no page", True)
        (m,) = self.found(log, "series")
        self.assertEqual((len(m.places), round(m.lost)), (3, 130))

    def test_handmade_needs_three_chats_and_skips_project_files(self):
        line = "const browser = await chromium.launch({ headless: true, args: [] });"
        scratch = f"cat > $S/shot.mjs <<'EOF'\n{line}\nEOF\nnode $S/shot.mjs"
        source = f"cat > src/app/page.js <<'EOF'\n{line.replace('chromium', 'somethingelse')}\nEOF\nnpm run build"
        for i in "abc":
            found = self.found(Log().run(0, 5, "a", scratch).run(9, 5, "b", source), "manual work", name=i * 8)
            self.assertEqual(len(found), int(i == "c"))

    def test_correction(self):
        log = (Log().owner(0, "why does it not work, wrong again").run(10, 100, "a", "ls")
               .owner(200, "Thanks, all good").run(210, 60, "b", "ls").owner(300, "I told you: no sound. Why didn't you do it"))
        (m,) = self.found(log, "correction")
        self.assertIn("I told you", m.places[0].quote)     # the first message is not a correction: there was no work yet

    def test_good_task_is_delivered_cheap_and_not_returned(self):
        def task(i, tokens, back=False):
            log = Log().owner(0, LEAD_WORDS + " b.md")
            for k in range(12):
                log.call(k + 1, f"{i}{k}", "ls", mid=f"{i}-{k}", usage={"output_tokens": tokens}).result(k + 1.5, f"{i}{k}")
            log.run(20, 1, f"{i}m", '"$UML_HUB/tools/dispatch/dispatch" merge')
            if back:
                log.owner(30, "Rejected by the owner")
            self.save(log, LEAD.format(f"demo-b-1215-12000{i}"), f"{i}" * 8)
        for i, (tokens, back) in enumerate([(100, False), (90, True), (1000, False), (1000, False), (1000, False)]):
            task(i, tokens, back)
        self.assertEqual([x[1].key for x in spend.good(spend.group_spend(self.load()))], ["00000000"])


class Commands(Base):
    def test_scan_is_limited_and_clean(self):
        mail = "ivan" + "@" + "example.com"
        for i in range(30):
            log = Log().owner(0, "start")
            for k in range(20):
                log.run(k * 200, 150, f"{i}-{k}", f"node tools/t{i}x{chr(97 + k)}.mjs {mail}", f"Error: crash {chr(97 + k)} {mail}", True)
            self.save(log.owner(5000, f"why didn't you do it again, write to {mail}"), name=f"{i:08d}")
        code, out, _ = self.cli("scan", "--since", "2026-12-15", "--until", "2026-12-17", "--max-chars", "9000", "--fixes", "/nope")
        self.assertEqual(code, 0)
        self.assertLessEqual(len(out), 9001)
        self.assertNotIn(mail, out)
        self.assertIn("00000000:", out)

    def test_show_opens_the_place_with_its_result(self):
        self.save(Log().call(0, "a", "npm test").call(1, "b", "ls").call(2, "c", "ls").result(3, "b").result(4, "c").result(90, "a", "Error: crash", True))
        code, out, _ = self.cli("show", "aaaaaaaa:1", "--around", "0")
        self.assertEqual(code, 0)
        self.assertIn("▶ 1 ", out)
        self.assertIn("crash", out)
        self.assertEqual(self.cli("show", "aaaaaaaa:x")[0], 1)
        self.assertEqual(self.cli("show", *["aaaaaaaa:1"] * 26)[0], 2)

    def test_past_fixes_before_and_after(self):
        path = os.path.join(self.base, "fixes.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump([{"what": "hook", "sign": "git-guard", "since": datetime.fromtimestamp(T0 + 500).isoformat()}], fh)
        no = "PreToolUse:Bash hook error: [git-guard] not allowed"
        self.save(Log().run(0, 1, "a", "x", no, True).run(600, 1, "b", "x", no, True).run(700, 1, "c", "x", no, True))
        (fix,) = fx.read(path)
        before, after, first = fx.check(fix, moments.find(self.load()))
        self.assertEqual((before, after, first.line), (1, 2, 3))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write('[{"what": "x"}]')
        self.assertRaises(ValueError, fx.read, path)

    def test_page_limits_and_escapes(self):
        one = {"title": "<b>", "what": "x", "quote": "ivan" + "@" + "example.com", "place": "a:1", "cost": "5 min",
               "kind": "hook", "fix": "y", "check": "z"}
        data = {"period": "a week", "read": "3 chats", "cost": "1", "problems": [one]}
        self.assertEqual(page.check(data), [])
        text = page.render(data)
        self.assertIn("&lt;b&gt;", text)
        self.assertNotIn("example.com", text)
        said = page.render({**data, "lang": "de", "text": {"title": "Chats", "hook": "Haken"}})
        self.assertIn('<html lang="de">', said)
        self.assertIn("Haken:", said)
        self.assertTrue(page.check({**data, "text": {"heading": "x"}}))
        self.assertTrue(page.check({**data, "problems": [one] * 8}))
        self.assertTrue(page.check({**data, "problems": [{**one, "kind": "wonder"}]}))


class RedactTests(unittest.TestCase):
    def test_keys_phones_and_inner_addresses(self):
        from redact import redact
        for text in ("sk_li" + "ve_" + "a1" * 10, "glpat" + "-" + "a1" * 10, "h" + "f_" + "aB" * 17, "123456789:" + "AA" + "b" * 33, "ab12" * 10,
                     "89161234567", "8 (916) 123-45-67", "0151 23456789", "https:" + "//api.internal-corp.ru/x?a=1", "http:" + "//10.1.2.3:8080/a", "db.prod.lan", "wiki.intranet"):
            with self.subTest(text=text[:6]):
                self.assertRegex(redact(f"here {text} there"), r"^here \[[^\]]+\] there$")
        for text in ("version 1.2." + "3.4", "https:" + "//github.com/a/b", "hooks.py:10", "left 2026-12-22 at 10:15", "internal error", "settings.local.json", "it is 12345 lines"):
            with self.subTest(text=text):
                self.assertEqual(redact(text), text)


if __name__ == "__main__":
    unittest.main()
