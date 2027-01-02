"""What a task leaves behind goes with its copy; what nobody deletes is named with its size."""
import time
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cleanup  # noqa: E402
import dispatch_core as core  # noqa: E402
import leftovers  # noqa: E402
from test_cleanup import LATER, TestCleanup as Base  # noqa: E402


class TestLeftovers(Base):
    def setUp(self):
        super().setUp()
        self.work = self.paths.state / "work/x"
        self.work.mkdir(parents=True)
        (self.work / "film.mp4").write_text("big")

    def test_the_working_folder_goes_with_the_copy_and_not_before(self):
        other = self.paths.state / "work/not-a-run"
        other.mkdir()
        self.sweep()
        self.assertTrue(self.work.is_dir(), "the task is open")
        self.finish()
        self.sweep()
        self.assertEqual((self.work.exists(), other.exists()), (False, True))

    def test_the_brief_names_it(self):
        run = {**core.load_run(self.paths, "x"), "role": "lead", "status_file": "s", "brief": "b"}
        self.assertIn(f"`{self.work}/`", core.build_brief(self.paths, run, "task"))
        self.assertNotIn(str(self.work), core.build_brief(self.paths, {**run, "role": "research", "report": "r"}, "task"))

    def test_big_folders_of_nobody_are_named_once_a_day(self):
        for name, size in (("old-probes", 60), ("artifacts", 65), ("small", 1), ("snapshots", 60), ("kept", 70)):
            (self.paths.state / name).mkdir(exist_ok=True)
            (self.paths.state / name / "a").write_bytes(b"x" * size * 1_000_000)
        now = time.time()
        self.sweep(now=now)
        said = "\n".join(core.cmd_status(self.sh, self.paths))
        self.assertRegex(said, r"Nobody deletes these folders in .*: kept [\d., ]+\w+, artifacts [\d., ]+\w+, old-probes [\d., ]+\w+\. Ask")
        (self.paths.state / "old-probes/a").unlink()
        self.sweep(now=now + 60)
        self.assertIn("old-probes", "\n".join(leftovers.lines(self.paths)))
        self.sweep(now=now + 86401)
        self.assertNotIn("old-probes", "\n".join(leftovers.lines(self.paths)))

    def test_a_copy_that_stays_is_in_the_status(self):
        self.finish()
        (self.wt / "new.txt").write_text("forgotten\n")
        self.sweep()
        self.assertIn("The copy of the closed task x stays: ", "\n".join(core.cmd_status(self.sh, self.paths)))

    def test_a_busy_merge_is_tried_again_soon(self):
        """It waited half an hour for a lock held for seconds (and a full one each time it was busy again)."""
        self.finish()
        with core.edit_run(self.paths, "x") as run:
            run["repo"] = {"name": "toys"}
        now = time.time() + LATER
        with core.file_lock(self.paths.state / "merge-toys.lock", wait=0):
            self.assertIn("x", self.sweep(now=now))
        at = core.read_json(cleanup.report_file(self.paths), None)["at"]
        self.assertLessEqual(at + cleanup.SWEEP_SEC - now, 300)


for name in [n for n in dir(Base) if n.startswith("test")]:
    setattr(TestLeftovers, name, None)  # those run in test_cleanup
del Base

if __name__ == "__main__":
    unittest.main()
