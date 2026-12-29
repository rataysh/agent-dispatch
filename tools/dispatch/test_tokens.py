"""`dispatch tokens`: right sums by day and model, and nothing but them."""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tokens  # noqa: E402

FROM, TO = dt.date(2026, 12, 1), dt.date(2026, 12, 31)


def said(mid, day, out, model="claude-opus-5-6", **more):
    return json.dumps({"timestamp": f"{day}T12:00:00Z", "message": {"id": mid, "model": model, "content": "private words", "usage": {"output_tokens": out, **more}}})


class TokensTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        patch = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.home / "claude"), "CODEX_HOME": str(self.home / "codex")})
        patch.start()
        self.addCleanup(patch.stop)

    def chat(self, name, *lines):
        f = self.home / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("\n".join(lines) + "\n")

    def test_an_answer_counts_once(self):
        """Several lines of one answer, and the same answer copied into a continued chat."""
        self.chat("claude/projects/p/a.jsonl", said("m1", "2026-12-20", 3), said("m1", "2026-12-20", 9, input_tokens=2), said("m2", "2026-12-21", 1, cache_read_input_tokens=50))
        self.chat("claude/projects/p/b/subagents/c.jsonl", said("m1", "2026-12-20", 9), said("m3", "2026-12-20", 4, cache_creation_input_tokens=6))
        self.assertEqual(tokens.rows(FROM, TO), [
            {"day": "2026-12-20", "model": "claude-opus-5-6", "input": 2, "cache_write": 6, "cache_read": 0, "output": 13},
            {"day": "2026-12-21", "model": "claude-opus-5-6", "input": 0, "cache_write": 0, "cache_read": 50, "output": 1}])

    def test_codex_input_is_without_the_cache(self):
        self.chat("codex/sessions/2026/12/20/rollout-1.jsonl", json.dumps({"timestamp": "2026-12-20T12:00:00Z", "type": "token_usage_record", "payload": {
            "response_id": "r1", "model": "gpt-6.3-astra", "usage": {"input_tokens": 100, "cached_input_tokens": 60, "cache_write_input_tokens": 10, "output_tokens": 5}}}))
        self.assertEqual(tokens.rows(FROM, TO), [{"day": "2026-12-20", "model": "gpt-6.3-astra", "input": 30, "cache_write": 10, "cache_read": 60, "output": 5}])

    def test_only_the_period_and_only_sums(self):
        self.chat("claude/projects/secret-project/chat-name.jsonl", said("m1", "2026-11-20", 3), said("m2", "2026-12-20", 5, model="words that are\nno name"), "{broken \"usage\"", said("m3", "2026-12-20", 0))
        for as_json in (False, True):
            text = tokens.command(None, FROM, TO, as_json)
            for private in ("private words", "secret-project", "chat-name", "no name", "2026-11-20"):
                self.assertNotIn(private, text)
            self.assertIn("other", text)

    def journals(self):
        """A dispatcher, its lead with a helper and a researcher, a run in Codex with its guardian, and an ordinary chat."""
        self.state = self.home / "state"
        for name, more in (("shop-1220-100000", {"role": "lead"}), ("shop-1220-110000", {"role": "research", "parent": "shop-1220-100000"}), ("game-1220-120000", {"role": "lead"})):
            self.chat(f"state/runs/{name}.json", json.dumps({"run_id": name, "title": "secret title", **more}))
        self.chat("state/dispatcher.json", json.dumps({"session_id": "now"}))
        start = "Your brief is in the file /s/briefs/{}.md. Read it whole and do it."
        typed = lambda text, **more: json.dumps({"type": "user", "message": {"role": "user", "content": text}, **more})  # noqa: E731
        woken = typed('<x>\nStop hook blocking error from command "Stop": dispatch watch: I am alive, no events.', origin={"kind": "task-notification"})
        self.lead = [typed(start.format("shop-1220-100000")), said("l1", "2026-12-20", 10)]
        self.chat("claude/projects/p/lead.jsonl", *self.lead)
        self.chat("claude/projects/p/lead/subagents/agent-1.jsonl", typed("Look at the tests"), said("l2", "2026-12-20", 20))
        self.chat("claude/projects/p/reader.jsonl", typed(start.format("shop-1220-110000")), said("r1", "2026-12-20", 40))
        self.chat("claude/projects/p/before.jsonl", typed("you are the dispatcher"), said("d1", "2026-12-20", 100), woken)
        self.chat("claude/projects/p/now.jsonl", typed("you are the dispatcher"), said("d2", "2026-12-21", 200))
        self.chat("claude/projects/p/person.jsonl", typed("private words"), said("o1", "2026-12-20", 1000),
                  json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": "Stop hook blocking error dispatch watch: x"}]}}), typed(start.format("shop-1220-100000")))
        self.chat("claude/projects/p/stranger.jsonl", typed(start.format("else-1220-100000")), said("o2", "2026-12-20", 2000))
        used = lambda rid, out: json.dumps({"timestamp": "2026-12-20T12:00:00Z", "type": "token_usage_record", "payload": {"response_id": rid, "model": "gpt-6.3-astra", "usage": {"output_tokens": out}}})  # noqa: E731
        root, guard = "0" * 36, "1" * 36
        self.chat(f"codex/sessions/2026/12/20/rollout-1-{root}.jsonl", json.dumps({"type": "session_meta", "payload": {"id": root, "session_id": root}}),
                  json.dumps({"type": "response_item", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": start.format("game-1220-120000")}]}}), used("c1", 4000))
        self.chat(f"codex/sessions/2026/12/20/rollout-2-{guard}.jsonl", json.dumps({"type": "session_meta", "payload": {"id": guard, "session_id": root, "parent_thread_id": root}}), used("c2", 8000))

    def by_run(self):
        out = {}
        for r in tokens.run_rows(FROM, TO, self.state):
            out[r["run"]] = out.get(r["run"], 0) + r["output"]
        return out

    def test_every_chat_has_its_place(self):
        self.journals()
        self.assertEqual(self.by_run(), {"dispatcher": 300, "shop-1220-100000": 70, "game-1220-120000": 12000, "other": 3000})

    def test_the_sum_by_run_is_the_whole_sum(self):
        self.journals()
        whole = lambda found: [sum(r[k] for r in found) for k in tokens.KINDS]  # noqa: E731
        self.assertEqual(whole(tokens.run_rows(FROM, TO, self.state)), whole(tokens.rows(FROM, TO)))

    def test_a_continued_chat_counts_once(self):
        """Continued as a run, and copied into a chat nobody knows: what was copied stays with the run."""
        self.journals()
        before = self.by_run()
        self.chat("claude/projects/p/again.jsonl", *self.lead, said("l3", "2026-12-21", 5))
        self.chat("claude/projects/p/copy.jsonl", *self.lead[1:], said("o3", "2026-12-21", 7))
        self.assertEqual(self.by_run(), {**before, "shop-1220-100000": 75, "other": 3007})

    def test_a_helper_of_an_untouched_chat_keeps_its_run(self):
        """The lead's own file is older than the period, only its helper worked since."""
        self.journals()
        os.utime(self.home / "claude/projects/p/lead.jsonl", (0, 0))
        self.assertEqual(self.by_run()["shop-1220-100000"], 60)

    def test_by_run_only_sums(self):
        self.journals()
        for as_json in (False, True):
            text = tokens.command(None, FROM, TO, as_json, self.state)
            for private in ("private words", "secret title", "person", "stranger", "else-1220", "before", "reader"):
                self.assertNotIn(private, text)
        lines = tokens.command(None, FROM, TO, False, self.state).splitlines()
        self.assertEqual([line.split()[0] for line in lines], ["run", "dispatcher", "game-1220-120000", "shop-1220-100000", "other", "total"])
        self.assertIn("100.0%", lines[-1])

    def test_nothing_spent(self):
        self.assertIn("No tokens", tokens.command(None, FROM, TO, False))


if __name__ == "__main__":
    unittest.main()
