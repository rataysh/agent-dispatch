"""A silent helper: the likely reason and one step, not a guess of three."""
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import dispatch_core as core  # noqa: E402
import machines  # noqa: E402
import phone  # noqa: E402
import silence  # noqa: E402
import test_machines as tm  # noqa: E402


class TestWhy(tm.Far):
    def event(self, answers, **said) -> str:
        self.hear(runs=[self.run_of()], **said)
        core.write_json(machines.folder(self.paths.state) / "book/info.json", {**machines.info(self.paths.state, "book"), "address": "10.0.0.9"})
        with mock.patch.object(silence.why, "__defaults__", (lambda address: answers,)):
            told = machines.events(self.paths, {}, self.now + 600)
        self.assertEqual(len(told), 1)
        return told[0]

    def test_asleep_or_offline(self):
        self.assertIn("asleep, closed", self.event(False, kept=True))

    def test_on_but_nobody_has_signed_in(self):
        said = self.event(True, kept=True)
        self.assertIn("sign in there", said)
        self.assertNotIn("asleep", said)

    def test_on_and_it_does_not_start_by_itself_there(self):
        self.assertIn("`dispatch machines` there starts it", self.event(True))

    def test_a_firewall_that_drops_the_ping_is_not_sleep(self):
        """31.12: the person worked at the helper, `ping` got no answer, Tailscale reached it: "most likely asleep" was said."""
        def run(argv, **kw):
            ours = "10.0.0.8" in argv
            return subprocess.CompletedProcess(argv, 0 if ours and argv[0] == "/x/tailscale" and argv[1] == "ping" and "--until-direct=false" in argv else 1, "", "")
        with mock.patch.object(silence.subprocess, "run", run), mock.patch.object(phone, "program", lambda: "/x/tailscale"):
            self.assertIs(silence.answers("10.0.0.8"), True)
            self.assertIs(silence.answers("10.0.0.9"), False)
        with mock.patch.object(silence.subprocess, "run", run), mock.patch.object(phone, "program", mock.Mock(side_effect=phone.Unknown("not installed"))):
            self.assertIs(silence.answers("10.0.0.8"), False)

    def test_a_goodbye_is_not_guessed_about_and_takes_no_orders(self):
        self.assertEqual(self.hear(bye="off")["orders"], [])
        self.assertFalse(machines.connected(self.paths.state, "book", self.now + 1))
        self.assertIn("switched off there", machines.lines(self.paths, self.now + 1)[0])
        self.hear()
        self.assertTrue(machines.connected(self.paths.state, "book", self.now + 1), "it is back")

    def test_both_versions_are_shown(self):
        with mock.patch.object(machines, "version", lambda paths: "0.9.8"):
            for said, words in (({"version": "0.9.7"}, "too old to update by itself"), ({"version": "0.9.7", "kept": True}, "it takes the new one by itself"), ({"version": "0.9.10", "kept": True}, "update this one"),
                                ({"version": "0.9.8", "kept": False}, "does NOT start by itself")):
                self.hear(**said)
                line = machines.lines(self.paths, self.now)[0]
                self.assertIn(f"version {said['version']}, here 0.9.8", line)
                self.assertIn(words, line)


if __name__ == "__main__":
    unittest.main()
