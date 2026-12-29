"""`dispatch tokens --pauses`: every reason of a rewrite is told from the others, a request counts once, and nothing but sums comes out."""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pauses  # noqa: E402
import tokens  # noqa: E402

FROM, TO = dt.date(2026, 12, 1), dt.date(2026, 12, 31)
START = dt.datetime(2026, 12, 20, 12, tzinfo=dt.timezone.utc)
BOUNDARY = json.dumps({"type": "system", "subtype": "compact_boundary", "content": "private words"})
BRIEF = "Your brief is in the file /s/briefs/{}.md. Read it whole and do it."


def asked(mid, minute, read=0, hour=0, short=0, model="claude-opus-5-6", out=1):
    return json.dumps({"timestamp": (START + dt.timedelta(minutes=minute)).isoformat(), "message": {"id": mid, "model": model, "content": "private words", "usage": {
        "input_tokens": 0, "cache_creation_input_tokens": hour + short, "cache_read_input_tokens": read, "output_tokens": out,
        "cache_creation": {"ephemeral_1h_input_tokens": hour, "ephemeral_5m_input_tokens": short}}}})


def typed(text, **more):
    return json.dumps({"type": "user", "message": {"role": "user", "content": text}, **more})


class PausesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.state = self.home / "state"
        patch = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.home / "claude"), "CODEX_HOME": str(self.home / "codex")})
        patch.start()
        self.addCleanup(patch.stop)

    def chat(self, name, *lines):
        f = self.home / "claude/projects/secret-project" / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("\n".join(lines) + "\n")

    def run_file(self, name, **run):
        f = self.state / "runs" / f"{name}.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"run_id": name, "title": "secret title", **run}))

    def rewrites(self):
        return [tuple(r.values()) for r in pauses.report(FROM, TO, self.state)["rewrites"]]

    def second(self, *lines):
        """The rewrites after the first request, which wrote 150 thousand for an hour."""
        self.chat("a.jsonl", asked("m1", 0, hour=150_000), *lines)
        return [r[1:] for r in self.rewrites() if r[1] != "first"]

    def test_the_first_request(self):
        self.chat("a.jsonl", asked("m1", 0, hour=50_000))
        self.assertEqual(self.rewrites(), [("other", "first", "<100k", "first request", 1, 50_000)])

    def test_expired(self):
        self.assertEqual(self.second(asked("m2", 61, read=20_000, hour=135_000)), [(">1h", "100-200k", "expired", 1, 130_000)])

    def test_a_live_cache_is_no_rewrite(self):
        """New words written after a pause within the hour, though there are many of them."""
        self.assertEqual(self.second(asked("m2", 59, read=150_000, hour=30_000)), [])

    def test_the_time_to_live_is_that_of_the_cache_before(self):
        self.chat("a.jsonl", asked("m1", 0, short=150_000), asked("m2", 4, read=150_000), asked("m3", 10, short=150_000))
        self.assertEqual([r[1:] for r in self.rewrites()][1:], [("5m-1h", "100-200k", "expired", 1, 150_000)])

    def test_compaction(self):
        self.assertEqual(self.second(BOUNDARY, asked("m2", 90, read=10_000, hour=40_000)), [(">1h", "<100k", "compaction", 1, 40_000)])

    def test_another_model(self):
        self.assertEqual(self.second(asked("m2", 1, hour=150_000, model="claude-sonnet-5-6")), [("<=5m", "100-200k", "model changed", 1, 150_000)])

    def test_something_else(self):
        self.assertEqual(self.second(asked("m2", 1, hour=210_000)), [("<=5m", ">200k", "other", 1, 150_000)])

    def test_a_request_counts_once(self):
        """Several lines of one answer; the chat continued in another file; a copy that lost its beginning; an error shown as an answer."""
        first, cold = asked("m1", 0, hour=150_000), asked("m2", 70, hour=150_000)
        self.chat("a.jsonl", first, first, cold, asked("m2", 71, hour=150_000, out=9), asked("e", 72, model="<synthetic>", out=0))
        self.chat("b.jsonl", first, cold)
        self.chat("c.jsonl", cold)
        got = pauses.report(FROM, TO, self.state)
        self.assertEqual([(r["reason"], r["cases"]) for r in got["rewrites"]], [("first request", 1), ("expired", 1)])
        self.assertEqual((got["written"], [(r["requests"], r["output"]) for r in got["spent"]]), (300_000, [(2, 10)]))

    def test_roles(self):
        """A researcher of a lead is a researcher here; a helper is a helper whoever started it, also when its file has a copy of the chat."""
        self.run_file("shop-1220-100000", role="lead")
        self.run_file("shop-1220-110000", role="research", parent="shop-1220-100000")
        self.run_file("shop-1220-120000", role="secret role")
        self.chat("lead.jsonl", typed(BRIEF.format("shop-1220-100000")), asked("l", 0, hour=1))
        self.chat("lead/subagents/agent-1.jsonl", asked("l", 0, hour=1), asked("s", 1, short=1))
        self.chat("reader.jsonl", typed(BRIEF.format("shop-1220-110000")), asked("r", 0, hour=1))
        self.chat("odd.jsonl", typed(BRIEF.format("shop-1220-120000")), asked("x", 0, hour=1))
        self.chat("hub.jsonl", typed('Stop hook blocking error from command "Stop": dispatch watch: no events.', origin={"kind": "task-notification"}), asked("d", 0, hour=1))
        self.assertEqual([(r["role"], r["requests"]) for r in pauses.report(FROM, TO, self.state)["spent"]],
                         [(role, 1) for role in ("dispatcher", "lead", "research", "subagent", "other")])

    def test_only_the_period_and_only_sums(self):
        self.run_file("shop-1220-100000", role="lead")
        self.chat("chat-name.jsonl", typed(BRIEF.format("shop-1220-100000")), asked("m0", -60 * 24 * 30, hour=77_777), asked("m1", 0, hour=150_000, model="words that are\nno name"), BOUNDARY,
                  "{broken \"usage\"", asked("m2", 90, hour=40_000))
        for as_json in (False, True):
            text = tokens.command(None, FROM, TO, as_json, self.state, True)
            for private in ("private words", "secret", "chat-name", "shop-1220", "no name", "2026-11-20"):
                self.assertNotIn(private, text)
            self.assertIn("compaction", text)
        self.assertEqual(pauses.report(FROM, TO, self.state)["written"], 190_000)

    def test_nothing_spent(self):
        self.assertIn("No tokens", tokens.command(None, FROM, TO, False, self.state, True))


if __name__ == "__main__":
    unittest.main()
