"""The load right after the computer wakes: an average of the minute before says nothing, the processor itself is asked."""
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import machine  # noqa: E402
import waking  # noqa: E402

T = 1_800_000_000.0


class TestLoad(unittest.TestCase):
    def load(self, average, woke, busy):
        with mock.patch.object(waking, "woke", lambda: woke), mock.patch.object(waking, "busy", lambda: busy), mock.patch.object(waking.time, "time", lambda: T), \
                mock.patch.object(machine.os, "getloadavg", lambda: (average * 10, 0, 0)), mock.patch.object(machine.os, "cpu_count", lambda: 10):
            return machine.load()

    def test_an_idle_computer_that_has_just_woken_is_not_busy(self):
        for average in (4.8, 2.2):
            self.assertLess(self.load(average, T - 30, 0.05), 1)

    def test_one_that_really_works_after_waking_is_busy(self):
        self.assertEqual(self.load(4.8, T - 30, 0.9), 4.8)

    def test_without_a_fresh_waking_or_an_answer_the_average_counts(self):
        for woke, busy in ((T - 3600, 0.05), (None, 0.05), (T + 50, 0.05), (T - 30, None)):
            self.assertEqual(self.load(4.8, woke, busy), 4.8, (woke, busy))


@unittest.skipUnless(sys.platform == "darwin", "only a Mac says it so")
class TestSystem(unittest.TestCase):
    def test_this_mac_answers(self):
        woke, busy = waking.woke(), waking.busy()
        self.assertTrue(woke is None or 1e9 < woke <= time.time(), woke)
        self.assertTrue(0 <= busy <= 1, busy)


if __name__ == "__main__":
    unittest.main()
