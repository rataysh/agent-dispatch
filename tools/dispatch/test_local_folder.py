"""The person's own checkout after a merge: what git does not have there stays, and "sent" is said apart from "not updated"."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import dispatch_core as core  # noqa: E402
import foreign  # noqa: E402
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
        self.assertRegex(self.merge(), r"^[0-9a-f]{10}$")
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

    def test_going_back_to_main(self):
        run = self.start()
        self.other_push("config.local", "from the server\n")
        td.git(self.repo, "fetch", "-q", "origin")
        said = core.cmd_stop(self.sh, self.paths, run["run_id"])
        self.kept()
        self.assertEqual(self.branch(), "main")
        self.assertIn("config.local", said)

    def test_going_back_when_main_has_the_file(self):
        td.git(self.repo, "add", "-f", "config.local")
        td.git(self.repo, "commit", "-qm", "main has it")
        td.git(self.repo, "push", "-q", "origin", "main")
        run = self.start()
        td.git(self.repo, "rm", "-q", "--cached", "config.local")
        td.git(self.repo, "commit", "-qm", "the branch does not")
        (self.repo / "config.local").write_text("newer\n")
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
