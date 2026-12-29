"""`dispatch machines check`: what stands in the way of a move, named without changing anything."""
import plistlib
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import moving  # noqa: E402
import test_dispatch as td  # noqa: E402
import two  # noqa: E402


class TestMoving(two.Two):
    def test_it_names_what_is_only_here_and_changes_nothing(self):
        td.git(self.toys, "commit", "-q", "--allow-empty", "-m", "only here")
        (self.toys / "new.txt").write_text("1")
        before = subprocess.run(["git", "-C", str(self.toys), "status", "--porcelain=v2", "--branch"], capture_output=True, text=True).stdout
        said = "\n".join(moving.report(self.paths))
        self.assertIn("toys: 1 files are not committed; 1 commits are only here", said)
        self.trust(self.lib)
        self.assertRegex("\n".join(moving.report(self.paths)), "NOT READY · game: .*not trusted")
        self.assertEqual(subprocess.run(["git", "-C", str(self.toys), "status", "--porcelain=v2", "--branch"], capture_output=True, text=True).stdout, before)

    def test_jobs_that_would_run_on_both_computers_are_named(self):
        jobs = self.root / "jobs"
        jobs.mkdir()
        for name, args in (("me.publish", ["/usr/bin/python3", str(Path.home() / "work/publish.py")]), ("com.vendor.update", [str(Path.home() / "Library/Vendor/update")]), ("com.other", ["/bin/ls"])):
            (jobs / f"{name}.plist").write_bytes(plistlib.dumps({"Label": name, "ProgramArguments": args}))
        (jobs / "broken.plist").write_text("no")
        self.assertEqual([name for _, name, _ in moving.scheduled(jobs)], ["me.publish"])

    def power(self, autorestart, vault):
        """The line about a power failure with these answers of the computer."""
        said = {"pmset": f"Battery Power:\n sleep                1\nAC Power:\n sleep                0\n autorestart          {autorestart}", "fdesetup": vault}
        with mock.patch.object(moving, "out", lambda *argv, **_: said[argv[0]]), mock.patch.object(moving.shutil, "which", lambda name: f"/usr/bin/{name}"):
            return next((ok, text) for ok, name, text in moving.sleeps() if name == "after a power failure")

    def test_with_filevault_the_computer_turns_on_but_waits_for_the_password(self):
        ok, text = self.power(1, "FileVault is On.")
        self.assertIsNone(ok)
        self.assertIn("waits for the password", text)
        self.assertEqual(self.power(1, "FileVault is On.\nEncryption in progress: Percent completed = 40")[0], None)

    def test_without_filevault_it_turns_on_and_an_unknown_answer_is_not_a_yes(self):
        ok, text = self.power(1, "FileVault is Off.")
        self.assertTrue(ok)
        self.assertNotIn("password", text)
        ok, text = self.power(1, "")
        self.assertIsNone(ok)
        self.assertIn("FileVault did not answer", text)
        self.assertIs(self.power(0, "FileVault is On.")[0], False)


if __name__ == "__main__":
    unittest.main()
