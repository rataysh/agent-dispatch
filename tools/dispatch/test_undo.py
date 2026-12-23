"""The way back of an ordinary folder: exactly what the person agreed to, in exactly that folder."""
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import dispatch_core as core  # noqa: E402
import installed  # noqa: E402
import plain  # noqa: E402
import undo  # noqa: E402


class TestUndo(installed.Installed):
    def setUp(self):
        super().setUp()
        self.notes = self.folder()
        self.connect(self.notes, checks="none")

    def begin(self) -> dict:
        run = self.start("notes")
        self.sh.terminals = []
        return run

    def undo(self, run, agreed=None) -> list[str]:
        return undo.cmd_undo(self.sh, self.paths, run["run_id"], agreed)

    def code(self, run) -> str:
        return re.fullmatch(r"Bring exactly this back: dispatch undo \S+ --apply (\w+)", self.undo(run)[-1])[1]

    def test_undo_brings_everything_back(self):
        (self.notes / "link").symlink_to("a.txt")
        (self.notes / "empty").mkdir()
        os.chmod(self.notes / "a.txt", 0o755)
        before, here = plain.look(self.notes), os.getcwd()
        run = self.begin()
        (self.notes / "a.txt").write_text("spoiled\n")
        os.chmod(self.notes / "a.txt", 0o644)
        (self.notes / "deep/b.txt").unlink()
        (self.notes / "deep").rmdir()
        (self.notes / "deep").write_text("a file instead of a folder\n")
        (self.notes / "link").unlink()
        (self.notes / "link").mkdir()
        (self.notes / "new/x").mkdir(parents=True)
        (self.notes / "new/x/y.txt").write_text("y")
        (self.notes / "empty").rmdir()
        self.assertIn("- changed: a.txt", self.undo(run))
        self.assertEqual((self.notes / "a.txt").read_text(), "spoiled\n", "without --apply it only shows")
        said = self.undo(run, self.code(run))
        self.assertEqual({k: v.st_mode for k, v in plain.look(self.notes).items()}, {k: v.st_mode for k, v in before.items()})
        self.assertEqual(((self.notes / "a.txt").read_text(), (self.notes / "deep/b.txt").read_text(), os.readlink(self.notes / "link")), ("one\n", "two\n", "a.txt"))
        aside = Path(said[-1].partition(": ")[2])
        self.assertEqual((aside / "a.txt").read_text(), "spoiled\n", "what was taken away is kept")
        self.assertEqual(os.getcwd(), here)

    def closed_folder(self) -> Path:
        closed = self.notes / "closed"
        (closed / "in").mkdir(parents=True)
        (closed / "in/a.txt").write_text("a\n")
        for path in (closed / "in", closed):
            path.chmod(0o555)
        self.addCleanup(plain.remove, self.root / "notes")
        self.addCleanup(plain.remove, self.root / "state/snapshots")
        return closed

    def test_a_folder_closed_to_writing_comes_back(self):
        closed = self.closed_folder()
        before, run = plain.look(self.notes), self.begin()
        for path in (closed, closed / "in"):
            path.chmod(0o755)
        (closed / "added/deep").mkdir(parents=True)
        (closed / "added/deep/x").write_text("x")
        (closed / "in/a.txt").unlink()
        (closed / "in/b.txt").write_text("b")
        for path in (closed / "added/deep", closed / "added", closed / "in", closed):
            path.chmod(0o555)
        self.undo(run, self.code(run))
        self.assertEqual({k: v.st_mode for k, v in plain.look(self.notes).items()}, {k: v.st_mode for k, v in before.items()})
        self.assertEqual((closed / "in/a.txt").read_text(), "a\n")

    def test_old_snapshots_with_a_closed_folder_go(self):
        self.closed_folder()
        for n in range(plain.KEEP + 2):
            with mock.patch.object(core, "new_run_id", lambda *a, n=n: f"r{n}"):
                self.begin()
            with core.edit_run(self.paths, f"r{n}") as run:
                run["state"] = "stopped"
        self.assertEqual(len([p for p in (self.paths.state / "snapshots").iterdir()]), plain.KEEP)

    def test_another_folder_at_the_same_path_is_not_touched(self):
        run = self.begin()
        (self.notes / "new.txt").write_text("agent\n")
        code = self.code(run)
        self.notes.rename(self.root / "moved")
        other = self.root / "other"
        other.mkdir()
        (other / "mine.txt").write_text("mine\n")
        for replace, back in ((lambda: self.notes.symlink_to(other), self.notes.unlink), (lambda: other.rename(self.notes), lambda: self.notes.rename(other))):
            replace()
            for agreed in (None, code):
                with self.assertRaisesRegex(core.DispatchError, "is not the folder the agent worked in"):
                    self.undo(run, agreed)
            self.assertEqual([p.name for p in self.notes.iterdir()], ["mine.txt"])
            back()
        (self.root / "moved").rename(self.notes)
        self.undo(run, code)
        self.assertFalse((self.notes / "new.txt").exists())

    def test_only_what_was_agreed_to(self):
        run = self.begin()
        (self.notes / "a.txt").write_text("agent\n")
        with self.assertRaisesRegex(core.DispatchError, "first the list"):
            self.undo(run, "")
        code = self.code(run)
        for name, text in (("later.txt", "mine\n"), ("a.txt", "AGENT\n")):  # a new file; the same list with other contents
            was = (self.notes / name).read_text() if (self.notes / name).exists() else None
            (self.notes / name).write_text(text)
            with self.subTest(name), self.assertRaisesRegex(core.DispatchError, "has changed since the list"):
                self.undo(run, code)
            self.assertEqual((self.notes / name).read_text(), text)
            (self.notes / name).write_text(was) if was else (self.notes / name).unlink()
        self.undo(run, code)
        self.assertEqual((self.notes / "a.txt").read_text(), "one\n")

    def test_what_appears_or_is_swapped_during_the_undo_survives(self):
        run = self.begin()
        (self.notes / "new").mkdir()
        (self.notes / "new/x.txt").write_text("agent\n")
        code, real, out = self.code(run), undo.drop, self.root / "out"
        out.mkdir()
        (out / "x.txt").write_text("agent\n")

        def file_appears(rel, now, aside):
            (self.notes / "new/mine.txt").write_text("mine\n")
            real(rel, now, aside)

        def root_is_swapped(rel, now, aside):
            if not (self.root / "moved").exists():
                self.notes.rename(self.root / "moved")
                self.notes.symlink_to(out)
            real(rel, now, aside)

        with mock.patch.object(undo, "drop", file_appears), self.assertRaisesRegex(core.DispatchError, "stopped half-way"):
            self.undo(run, code)
        self.assertEqual((self.notes / "new/mine.txt").read_text(), "mine\n")
        (self.notes / "new/mine.txt").unlink()
        (self.notes / "new/x.txt").write_text("agent\n")
        with mock.patch.object(undo, "drop", root_is_swapped):
            self.undo(run, self.code(run))
        self.assertEqual((out / "x.txt").read_text(), "agent\n", "the folder behind the new link is not touched")
        self.assertEqual(sorted(p.name for p in (self.root / "moved").iterdir()), ["a.txt", "deep"])

    def test_what_was_taken_away_outlives_the_snapshots(self):
        run = self.begin()
        (self.notes / "a.txt").write_text("mine\n")
        aside = Path(self.undo(run, self.code(run))[-1].partition(": ")[2])
        for _ in range(plain.KEEP + 1):
            self.begin()
        self.assertFalse(Path(run["plain"]["snapshot"]).exists())
        self.assertEqual((aside / "a.txt").read_text(), "mine\n")

    def test_a_run_of_an_earlier_version_and_a_long_list(self):
        run = self.begin()
        with core.edit_run(self.paths, run["run_id"]) as record:
            del record["plain"]["root"]
        for n in range(undo.SHOWN + 5):
            (self.notes / f"n{n}.txt").write_text("x")
        said = self.undo(run)
        self.assertIn("earlier version", " ".join(said))
        full = Path(next(x for x in said if x.startswith("- and 5 more")).partition(": ")[2])
        self.assertEqual(len(full.read_text().splitlines()), undo.SHOWN + 5)
        self.undo(run, self.code(run))
        self.assertEqual(sorted(p.name for p in self.notes.iterdir()), ["a.txt", "deep"])

    def test_switched_off_it_only_shows(self):
        run = self.begin()
        (self.notes / "a.txt").write_text("x")
        code = self.code(run)
        self.dispatch("off")
        with self.assertRaisesRegex(core.DispatchError, "switched off"):
            self.undo(run, code)
        self.assertTrue(self.undo(run))
        self.assertEqual((self.notes / "a.txt").read_text(), "x")


if __name__ == "__main__":
    unittest.main()
