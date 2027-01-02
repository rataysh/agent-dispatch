"""The person's own checkout after a merge: what git does not have there stays, and "sent" is said apart from "not updated"."""
import contextlib
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import dispatch_core as core  # noqa: E402
import foreign  # noqa: E402
import git_names  # noqa: E402
import main_copy  # noqa: E402
import test_dispatch as td  # noqa: E402
import test_main_copy  # noqa: E402

ONLY = "the only copy\n"


def ignore(repo: Path, *names: str) -> None:
    with open(repo / ".git/info/exclude", "a") as f:
        f.write("".join(f"{n}\n" for n in names))


class TestAfterMerge(td.MergeBase):
    def merge(self) -> str:
        self.commit(self.wt, "b.txt", "b\n")
        said = core.cmd_merge(self.sh, self.paths, "x")
        self.assertIn("b.txt", self.origin_log(), "the work is sent whatever happens to the folder")
        self.assertEqual(core.load_run(self.paths, "x")["state"], "merged")
        return said

    def stays(self, name: str, text: str = ONLY) -> None:
        said = self.merge()
        self.assertEqual((self.repo / name).read_text(), text)
        self.assertFalse((self.repo / "b.txt").exists())
        self.assertRegex(said, r"^[0-9a-f]{10}\n")
        self.assertIn(f"NOT updated: {self.repo.resolve()}", said)
        self.assertIn("The work is sent", said)

    def test_an_ignored_file_is_not_replaced(self):
        ignore(self.repo, "config.local")
        (self.repo / "config.local").write_text(ONLY)
        self.other_push("config.local", "from the server\n")  # by another person: the agent has not touched it
        self.stays("config.local")

    def test_an_ignored_folder_and_a_file_in_place_of_one(self):
        ignore(self.repo, "data", "cache")
        (self.repo / "data").write_text(ONLY)
        (self.repo / "cache").mkdir()
        (self.repo / "cache/x").write_text(ONLY)
        self.other_push("data/a.txt", "from the server\n")
        self.other_push("cache", "a file now\n")
        self.stays("data")
        self.assertEqual((self.repo / "cache/x").read_text(), ONLY)

    def test_edits_that_are_not_committed_stay_without_a_stash(self):
        td.git(self.repo, "config", "merge.autoStash", "true")
        (self.repo / "a.txt").write_text(ONLY)
        self.other_push("a.txt", "from the server\n")
        self.stays("a.txt")
        self.assertEqual(self.sh.git(self.repo, "stash", "list")[1], "")

    def test_nothing_in_the_way(self):
        ignore(self.repo, "config.local")
        (self.repo / "config.local").write_text(ONLY)
        self.assertRegex(self.merge(), rf"^[0-9a-f]{{10}}\nThe person's folder {self.repo.resolve()} is updated too$")
        self.assertTrue((self.repo / "b.txt").is_file())
        self.assertEqual((self.repo / "config.local").read_text(), ONLY)


class TestTheMainCopy(test_main_copy.MainCopy):
    """The lead in the main copy: the folder changes its branch, the ignored files in it are the person's."""

    def setUp(self):
        super().setUp()
        ignore(self.repo, "config.local")
        (self.repo / "config.local").write_text(ONLY)

    def kept(self) -> None:
        self.assertEqual((self.repo / "config.local").read_text(), ONLY)

    def test_taking_it(self):
        self.other_push("config.local", "from the server\n")
        with self.assertRaisesRegex(core.DispatchError, "config.local"):
            self.start()
        self.kept()
        self.assertEqual(self.branch(), "main")

    def test_the_rebase_before_a_merge(self):
        run = self.start()
        self.commit(self.repo, "projects/demo-a/new.txt", "n\n")
        self.other_push("config.local", "from the server\n")
        with self.assertRaisesRegex(core.DispatchError, "merge refused.*config.local"):
            core.cmd_merge(self.sh, self.paths, run["run_id"])
        self.kept()
        self.assertNotIn("projects/demo-a/new.txt", self.origin_log())

    def test_a_file_the_branch_added_and_took_back(self):
        run = self.start()
        (self.repo / "projects/demo-a/new.txt").write_text("n\n")
        td.git(self.repo, "add", "-f", "config.local", "projects/demo-a/new.txt")
        td.git(self.repo, "commit", "-qm", "by mistake")
        td.git(self.repo, "rm", "-q", "--cached", "config.local")
        td.git(self.repo, "commit", "-qm", "take it back")
        (self.repo / "config.local").write_text("newer\n")
        self.other_push("c.txt", "c\n")
        with self.assertRaisesRegex(core.DispatchError, "merge refused.*config.local"):
            core.cmd_merge(self.sh, self.paths, run["run_id"])
        self.assertEqual((self.repo / "config.local").read_text(), "newer\n")

    def tracked_then_not(self) -> dict:
        """main has config.local; the branch takes it out of git, and the file that stayed is the only copy of a newer text."""
        td.git(self.repo, "add", "-f", "config.local")
        td.git(self.repo, "commit", "-qm", "main has it")
        td.git(self.repo, "push", "-q", "origin", "main")
        run = self.start()
        td.git(self.repo, "rm", "-q", "--cached", "config.local")
        td.git(self.repo, "commit", "-qm", "the branch does not")
        (self.repo / "config.local").write_text("newer\n")
        return run

    def refused(self, run: dict, name: str = "config.local", text: str = "newer\n", why: str | None = None) -> None:
        head, there = self.sh.git(self.repo, "rev-parse", "HEAD")[1], td.git(self.repo, "ls-remote", "origin")
        with self.assertRaisesRegex(core.DispatchError, f"merge refused.*{why or name}"):
            core.cmd_merge(self.sh, self.paths, run["run_id"])
        self.assertEqual((self.repo / name).read_text(), text)
        self.assertEqual(self.sh.git(self.repo, "rev-parse", "HEAD")[1], head)
        self.assertEqual(td.git(self.repo, "ls-remote", "origin"), there)

    def test_a_file_the_branch_took_out_of_git(self):
        run = self.tracked_then_not()
        self.other_push("c.txt", "c\n")
        self.refused(run)

    def test_a_name_with_a_line_break_in_it(self):
        ignore(self.repo, "*.local*", "?odd*")
        names = ("lf.local\n", "cr.local\r", "crlf.local\r\n", "\nodd", "in\nside.local")
        for name in names:
            (self.repo / name).write_text(ONLY)
        td.git(self.repo, "add", "-f", *names)
        td.git(self.repo, "commit", "-qm", "main has them")
        td.git(self.repo, "push", "-q", "origin", "main")
        run = self.start()
        td.git(self.repo, "rm", "-q", "--cached", *names)
        td.git(self.repo, "commit", "-qm", "the branch does not")
        for name in names:
            (self.repo / name).write_text("newer\n")
        self.other_push("c.txt", "c\n")
        for name in names:
            with self.subTest(name=name):
                self.refused(run, name, why=re.escape(ascii(name)))
                (self.repo / name).rename(Path(self.tmp.name) / f"kept-{names.index(name)}")
        self.assertEqual(main_copy.in_the_way(self.sh, self.repo, "refs/remotes/origin/main"), [])

    def test_a_list_that_is_not_clear_stops_the_rebase(self):
        run = self.tracked_then_not()
        self.other_push("c.txt", "c\n")
        plain = git_names.output
        for cut in (lambda raw: raw[:-1], lambda raw: raw + b"\0"):
            with mock.patch.object(git_names, "output", lambda cwd, *a, **kw: cut(plain(cwd, *a, **kw)) if a[0] == "ls-tree" else plain(cwd, *a, **kw)):
                self.refused(run, why="cannot tell which files.*is not clear")

    def test_the_main_copy_itself_has_a_line_break_in_its_name(self):
        odd, near = (Path(self.tmp.name) / n for n in ("odd\nname", "odd"))
        for folder in (odd, near):
            td.git(self.repo, "clone", "-q", str(self.repo), str(folder))
        self.assertEqual(main_copy.main_path(odd), odd.resolve())
        self.assertEqual(core.main_checkout(self.sh, odd), odd.resolve())

    def test_the_same_in_a_branch_with_a_merge(self):
        run = self.tracked_then_not()
        tree = self.sh.git(self.repo, "rev-parse", "HEAD^{tree}")[1].strip()
        two = self.sh.git(self.repo, "commit-tree", tree, "-p", "HEAD", "-p", "HEAD~1", "-m", "a merge")[1].strip()
        td.git(self.repo, "reset", "-q", "--soft", two)
        self.other_push("c.txt", "c\n")
        self.refused(run)

    def test_main_is_inside_already_and_the_file_stays(self):
        run = self.tracked_then_not()
        core.cmd_merge(self.sh, self.paths, run["run_id"], outside="the file leaves git")
        self.assertEqual((self.repo / "config.local").read_text(), "newer\n")
        core.cmd_stop(self.sh, self.paths, run["run_id"])
        self.assertEqual((self.repo / "config.local").read_text(), "newer\n")
        self.assertEqual(self.branch(), "main")

    def test_a_file_that_was_in_main_only_for_a_while(self):
        run = self.start()
        self.commit(self.repo, "projects/demo-a/new.txt", "n\n")
        self.other_push("config.local", "from the server\n")
        other = Path(self.tmp.name) / "other"
        td.git(other, "rm", "-q", "config.local")
        td.git(other, "commit", "-qm", "out again")
        td.git(other, "push", "-q", "origin", "main")
        self.refused(run, text=ONLY)

    def test_a_folder_renamed_in_main_does_not_carry_the_new_file_onto_a_local_one(self):
        (self.repo / "projects/demo-a/old").mkdir()
        for n in "123":
            self.commit(self.repo, f"projects/demo-a/old/{n}.txt", f"{n}\n" * 9)
        td.git(self.repo, "push", "-q", "origin", "main")
        run = self.start()
        self.commit(self.repo, "projects/demo-a/old/new.txt", "n\n")
        other = Path(self.tmp.name) / "other"
        self.other_push("c.txt", "c\n")
        td.git(other, "mv", "projects/demo-a/old", "projects/demo-a/fresh")
        td.git(other, "commit", "-qm", "rename")
        td.git(other, "push", "-q", "origin", "main")
        ignore(self.repo, "projects/demo-a/fresh/new.txt")
        (self.repo / "projects/demo-a/fresh").mkdir()
        (self.repo / "projects/demo-a/fresh/new.txt").write_text(ONLY)
        with contextlib.suppress(core.DispatchError):
            core.cmd_merge(self.sh, self.paths, run["run_id"])
        self.assertEqual((self.repo / "projects/demo-a/fresh/new.txt").read_text(), ONLY)

    def test_what_git_has_is_not_in_the_way(self):
        self.commit(self.repo, "part", "a file\n")
        self.commit(self.repo, "Name.txt", "case\n")
        td.git(self.repo, "push", "-q", "origin", "main")
        run = self.start()
        self.commit(self.repo, "projects/demo-a/new.txt", "n\n")
        other = Path(self.tmp.name) / "other"
        self.other_push("c.txt", "c\n")
        td.git(other, "rm", "-q", "part")
        (other / "part").mkdir()
        (other / "part/a.txt").write_text("in a folder now\n")
        td.git(other, "mv", "Name.txt", "name.txt")
        td.git(other, "add", "-A")
        td.git(other, "commit", "-qm", "moves")
        td.git(other, "push", "-q", "origin", "main")
        core.cmd_merge(self.sh, self.paths, run["run_id"])
        self.assertTrue((self.repo / "part/a.txt").is_file())
        self.kept()

    def test_git_did_not_list_the_files(self):
        run = self.tracked_then_not()
        self.other_push("c.txt", "c\n")
        plain, output = self.sh.git, git_names.output
        for broken in ("ls-files", "ls-tree", "rev-list", "diff-tree", "config"):
            def git(cwd, *args, **kw):
                return (128, "", "fatal: made up") if args[0] == broken else plain(cwd, *args, **kw)

            def listed(cwd, *args, **kw):
                if args[0] == broken:
                    raise git_names.Unclear("fatal: made up")
                return output(cwd, *args, **kw)
            with self.subTest(broken=broken), mock.patch.object(self.sh, "git", git), mock.patch.object(git_names, "output", listed):
                self.refused(run, why="cannot tell which files.*made up")

    def test_git_did_not_say_whether_there_are_edits(self):
        plain = self.sh.git

        def git(cwd, *args, **kw):
            return (128, "", "fatal: made up") if args[0] == "status" else plain(cwd, *args, **kw)
        with mock.patch.object(self.sh, "git", git), self.assertRaisesRegex(core.DispatchError, "cannot tell whether.*made up"):
            self.start()
        self.assertEqual(self.branch(), "main")
        run = self.start()
        with mock.patch.object(self.sh, "git", git):
            self.assertIn("cannot tell whether", core.cmd_stop(self.sh, self.paths, run["run_id"]))
        self.assertEqual(self.branch(), run["branch"])

    def test_going_back_to_main(self):
        run = self.start()
        self.other_push("config.local", "from the server\n")
        td.git(self.repo, "fetch", "-q", "origin")
        said = core.cmd_stop(self.sh, self.paths, run["run_id"])
        self.kept()
        self.assertEqual(self.branch(), "main")
        self.assertIn("config.local", said)

    def test_going_back_when_main_has_the_file(self):
        run = self.tracked_then_not()
        self.assertIn("config.local", core.cmd_stop(self.sh, self.paths, run["run_id"]))
        self.assertEqual((self.repo / "config.local").read_text(), "newer\n")


class TestOwn(foreign.World):
    """A repository of the person's own: the same, through its own main copy."""

    def test_the_persons_folder(self):
        ignore(self.toys, "config.local")
        (self.toys / "config.local").write_text(ONLY)
        run = self.start()
        other = self.root / "other"
        td.git(self.root, "clone", "-q", str(self.root / "toys.git"), str(other))
        self.push(other, "Add config", {"config.local": "from the server\n"})
        self.commit(run, {"game/a.js": "1\n"}, "Add a")
        said = core.cmd_merge(self.sh, self.paths, run["run_id"])
        self.assertEqual(self.log("toys")[:2], ["Add a", "Add config"])
        self.assertIn(f"NOT updated: {self.toys}", said)
        self.assertEqual((self.toys / "config.local").read_text(), ONLY)


if __name__ == "__main__":
    unittest.main()
