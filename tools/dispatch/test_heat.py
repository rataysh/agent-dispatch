"""Heat of the Mac: what gets into the journal and which stage the rules go by. The Mac itself is never warmed: the level is made up."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import heat  # noqa: E402

T = 1_800_000_000.0


class HeatCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        (self.state / "runs").mkdir()

    def look(self, level, at, work=lambda state: ["Unity"]):
        return heat.look(self.state, at, lambda: level, work)

    def rows(self):
        path = self.state / "heat/journal.jsonl"
        return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


class TestJournal(HeatCase):
    def test_a_change_is_one_line_with_its_work_and_quiet_looks_are_none(self):
        for level, at in ((0, 0), (0, 20), (0, 90), (1, 110), (1, 130), (1, 200), (0, 208)):
            self.look(level, T + at)
        self.assertEqual([(r["at"], r["level"], r["work"]) for r in self.rows()], [(heat.stamp(T), 0, []), (heat.stamp(T + 110), 1, ["Unity"]), (heat.stamp(T + 208), 0, ["Unity"])])
        self.assertEqual(heat.said(self.state, T + 208), {"level": 0, "stage": 1, "since": T + 208})

    def test_time_nobody_watched_is_not_passed_for_quiet(self):
        self.look(0, T)
        self.look(0, T + heat.GAP + 1)
        self.assertEqual(self.rows()[1]["not_watched_since"], heat.stamp(T))
        self.assertIn(f"nobody looked since {heat.stamp(T)}", heat.journal(self.state)[1])
        self.assertEqual(heat.said(self.state, T + 2 * heat.GAP + 2), {}, "an old look says nothing")

    def test_no_answer_of_the_mac_is_written_down_and_another_system_has_no_journal(self):
        with mock.patch.object(heat, "MAC", False):
            self.assertIsNone(self.look(None, T))
        self.assertFalse((self.state / "heat").exists())
        with mock.patch.object(heat, "MAC", True):
            self.look(None, T)
        self.assertEqual((self.rows()[0]["name"], heat.said(self.state, T)["level"]), ("no answer", None))

    def test_a_broken_file_stops_nobody(self):
        self.look(1, T)
        (self.state / "heat/now.json").write_text("{")
        self.assertEqual(self.look(1, T + 1), 1)
        self.assertEqual(heat.look(self.state / "gone", T, lambda: 1), 1)

    def test_heavy_programs_are_named_with_their_task_and_without_their_words(self):
        (self.state / "runs/game-1.json").write_text("{}")
        out = {"-Axo": "  7   4.6 /Apps/Blender.app/MacOS/Blender\n  8  90.0 /Apps/My Tool.app/My Tool\n  9  80,5 /usr/bin/node\n 10 1.0 /bin/zsh\n 11 0.1 /U/Unity\n", "7": "Blender -b secret.blend", "11": "Unity -projectPath /c/game-1/x"}
        self.assertEqual(heat.work(self.state, lambda *a: out[a[0] if a[0] == "-Axo" else a[-1]]), ["Blender", "Unity (game-1)", "My Tool", "node"])

    @unittest.skipUnless(heat.MAC, "the level is asked from macOS")
    def test_the_system_answers(self):
        self.assertIn(heat.level(), range(len(heat.NAMES)))


class TestStage(HeatCase):
    def stages(self, *looks):
        """[(second, level)] → the stage after each look."""
        out = []
        for at, level in looks:
            self.look(level, T + at)
            out.append(heat.stage(self.state, level, T + at))
        return out

    def test_hot_counts_after_two_minutes_in_a_row(self):
        self.assertEqual(self.stages((0, 2), (60, 2), (119, 2), (120, 2)), [1, 1, 1, 2])

    def test_a_moment_below_hot_starts_the_two_minutes_anew(self):
        self.assertEqual(self.stages((0, 2), (100, 1), (110, 2), (200, 2), (229, 2), (230, 2)), [1, 1, 1, 1, 1, 2])

    def test_critical_counts_at_once_and_is_hot_when_the_level_falls(self):
        self.assertEqual(self.stages((0, 0), (10, 3), (20, 4), (30, 1)), [0, 3, 3, 2])

    def test_the_way_back_is_a_whole_minute_of_normal(self):
        self.assertEqual(self.stages((0, 1), (10, 0), (69, 0), (70, 0)), [1, 1, 1, 0])
        self.assertEqual(self.stages((100, 1), (110, 0), (150, 1), (160, 0), (219, 0), (220, 0)), [1, 1, 1, 1, 1, 0])

    def test_hot_holds_through_warm_until_that_minute(self):
        self.assertEqual(self.stages((0, 3), (20, 1), (200, 1), (210, 0), (270, 0)), [3, 2, 2, 2, 0])

    def test_what_was_before_a_long_gap_says_nothing(self):
        self.assertEqual(self.stages((0, 3), (heat.GAP + 1, 0)), [3, 0])
        self.assertEqual(self.stages((1000, 2), (1000 + heat.GAP + 1, 2)), [1, 1], "nobody saw that it was hot all the time")

    def test_no_answer_holds_nothing(self):
        with mock.patch.object(heat, "MAC", True):
            self.assertEqual(self.stages((0, 3), (20, None)), [3, 0])

    def test_one_look_without_an_answer_does_not_cool_the_mac_down(self):
        with mock.patch.object(heat, "MAC", True):
            self.assertEqual(self.stages((0, 2), (120, 2), (140, None), (160, None), (180, 2), (200, 1)), [1, 2, 0, 0, 2, 2])
            self.assertEqual(self.stages((1000, 3), (1020, None), *((1020 + 60 * i, None) for i in range(1, 9)), (1520, 1))[-1], 1, "long silence says nothing")


if __name__ == "__main__":
    unittest.main()
