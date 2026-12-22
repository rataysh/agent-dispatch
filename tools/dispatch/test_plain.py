"""A project that is an ordinary folder: a snapshot, one agent at a time, the way back."""
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import dispatch_core as core  # noqa: E402
import installed  # noqa: E402
import plain  # noqa: E402


class TestPlain(installed.Installed):
    def setUp(self):
        super().setUp()
        self.notes = self.folder()
        self.said = self.connect(self.notes, checks="test -f a.txt")

    def live(self, *runs):
        self.sh.terminals = [{"handle": r["terminal"], "paneKey": r["pane"]} for r in runs]

    def test_the_agent_works_in_the_folder_and_nowhere_else(self):
        run = self.start("notes")
        self.assertTrue(self.command().startswith(f"cd {self.notes} && "))
        self.assertEqual(sorted(p.name for p in self.notes.iterdir()), ["a.txt", "deep"], "nothing of ours in the folder")
        for path, allowed in ((self.notes / "new.txt", True), (self.root / "mine/rules.md", False), (Path(run["worktree"]) / "CLAUDE.md", False),
                              (self.toys / "game/ok.txt", False), (self.paths.state / "problems/x.md", True)):
            self.assertEqual(self.hook("scope-guard", "Write", {"file_path": str(path)}, self.notes) is None, allowed, path)
        brief = Path(run["brief"]).read_text()
        self.assertIn(f"dispatch undo {run['run_id']}", brief)
        self.assertNotIn("Commit", brief.split("## The project is an ordinary folder")[1])

    def test_undo_brings_everything_back(self):
        (self.notes / "link").symlink_to("a.txt")
        (self.notes / "empty").mkdir()
        os.chmod(self.notes / "a.txt", 0o755)
        before = plain.look(self.notes)
        run = self.start("notes")
        (self.notes / "a.txt").write_text("spoiled\n")
        os.chmod(self.notes / "a.txt", 0o644)
        (self.notes / "deep/b.txt").unlink()
        (self.notes / "deep").rmdir()
        (self.notes / "deep").write_text("a file instead of a folder\n")
        (self.notes / "link").unlink()
        (self.notes / "link").mkdir()
        (self.notes / "new/x").mkdir(parents=True)
        (self.notes / "empty").rmdir()
        self.live()
        said = plain.cmd_undo(self.sh, self.paths, run["run_id"], False)
        self.assertIn("- changed: a.txt", said)
        self.assertEqual((self.notes / "a.txt").read_text(), "spoiled\n", "without --apply it only shows")
        said = plain.cmd_undo(self.sh, self.paths, run["run_id"], True)
        self.assertEqual({k: v.st_mode for k, v in plain.look(self.notes).items()}, {k: v.st_mode for k, v in before.items()})
        self.assertEqual(((self.notes / "a.txt").read_text(), (self.notes / "deep/b.txt").read_text(), os.readlink(self.notes / "link")), ("one\n", "two\n", "a.txt"))
        aside = Path(said[-1].removeprefix("What was there: "))
        self.assertEqual((aside / "a.txt").read_text(), "spoiled\n", "what was taken away is kept")

    def test_one_agent_at_a_time(self):
        first = self.start("notes")
        self.live(first)
        self.connect(self.notes / "deep", name="inner")
        self.trust(self.notes, self.notes / "deep")
        for project in ("notes", "inner"):
            with self.assertRaisesRegex(core.DispatchError, "one agent at a time"):
                self.start(project)
        with self.assertRaisesRegex(core.DispatchError, "first `dispatch stop"):
            plain.cmd_undo(self.sh, self.paths, first["run_id"], True)
        for kw in ({"role": "worker", "scope": "x", "done": "x"}, {"scope": "deep"}):
            with self.assertRaisesRegex(core.DispatchError, "one agent at a time"):
                self.start("notes", **kw)
        self.status(first, state="done", nothing_to_ship="in the folder")
        self.assertNotEqual(self.start("notes")["run_id"], first["run_id"])
        self.assertEqual(core.load_run(self.paths, first["run_id"])["state"], "stopped")

    def test_accepted_only_with_a_green_check(self):
        run = self.start("notes")
        self.status(run, state="done", nothing_to_ship="the work is in the folder")
        self.assertIn("passed", core.cmd_merge(self.sh, self.paths, run["run_id"]))
        self.assertEqual(core.load_run(self.paths, run["run_id"])["state"], "merged")
        (self.notes / "a.txt").unlink()
        with self.assertRaisesRegex(core.DispatchError, "failed"):
            core.cmd_merge(self.sh, self.paths, run["run_id"])

    def test_old_snapshots_go_and_an_untrusted_folder_waits(self):
        runs = []
        for _ in range(plain.KEEP + 2):
            self.live()
            runs.append(self.start("notes"))
        kept = [r for r in runs if Path(r["plain"]["snapshot"]).is_dir()]
        self.assertEqual(len(kept), plain.KEEP)
        with self.assertRaisesRegex(core.DispatchError, "is gone"):
            plain.cmd_undo(self.sh, self.paths, runs[0]["run_id"], False)
        self.trust()
        with self.assertRaisesRegex(core.DispatchError, "not trusted yet in Claude Code"):
            self.start("notes")


if __name__ == "__main__":
    unittest.main()
