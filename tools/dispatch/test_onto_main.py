"""A conflict resolved in the built dist/ does not get in the way again; the checks and the branch name are as strict as before."""
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import test_dispatch as td  # noqa: E402

BUILD = "cat kit.js game.txt > dist.js\n"


class TestOntoMain(td.MergeBase):
    """dist.js is built from kit.js (a shared kit, main changes it) and game.txt (the game)."""

    def setUp(self):
        super().setUp()
        card = "---\nkind: web\nchecks: cat ../../kit.js ../../game.txt | cmp - ../../dist.js\n---\n"
        (self.wt / "projects/demo-a/PROJECT.md").write_text(card)
        (self.wt / "kit.js").write_text("kit 1\n")
        self.build("game 1\n", "base")
        td.git(self.wt, "push", "origin", "HEAD:main")
        self.build("game 2\n", "feat: chapter\n\nCo-Authored-By: A <a@a>")
        self.build("game 3\n", "fix: small change\n\nCo-Authored-By: A <a@a>")
        self.move_main("kit 2\n")

    def build(self, game, message):
        (self.wt / "game.txt").write_text(game)
        subprocess.run(BUILD, shell=True, cwd=self.wt, check=True)
        td.git(self.wt, "add", "-A")
        td.git(self.wt, "commit", "-m", message)

    def move_main(self, kit):
        self.other_push("kit.js", kit)
        self.other_push("dist.js", kit + "game 1\n")

    def take_main(self, rebuild=True):
        """The lead merged main into its branch; it resolved the conflict in the build (or not) by rebuilding."""
        td.git(self.wt, "fetch", "origin")
        subprocess.run(["git", "merge", "origin/main"], cwd=self.wt, capture_output=True)
        if rebuild:
            subprocess.run(BUILD, shell=True, cwd=self.wt, check=True)
        else:
            (self.wt / "dist.js").write_text("an old build\n")
        td.git(self.wt, "add", "-A")
        td.git(self.wt, "commit", "-m", "merge main")

    def git_out(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.wt, check=True, capture_output=True, text=True).stdout.strip()

    def test_conflict_is_refused_with_the_way_out(self):
        before = self.git_out("rev-parse", "HEAD")
        with self.assertRaisesRegex(core.DispatchError, "git merge origin/main.*rebuild"):
            core.cmd_merge(self.sh, self.paths, "x")
        self.assertEqual((self.git_out("rev-parse", "HEAD"), self.git_out("status", "--porcelain")), (before, ""))

    def test_taken_main_merges_in_one_command(self):
        self.take_main()
        main = self.git_out("rev-parse", "origin/main")
        core.cmd_merge(self.sh, self.paths, "x")
        self.assertEqual(self.git_out("show", "main:dist.js", cwd=self.origin), "kit 2\ngame 3")
        self.assertEqual(self.git_out("log", "--format=%H", f"{main}..main", cwd=self.origin).count("\n"), 0, "one commit")
        self.assertEqual(self.git_out("log", "-1", "--format=%B", "main", cwd=self.origin),
                         "feat: chapter\n\n- fix: small change\n\nCo-Authored-By: A <a@a>")

    def test_main_moved_on_without_conflict(self):
        self.take_main()
        self.other_push("other.txt", "other\n")
        core.cmd_merge(self.sh, self.paths, "x")
        self.assertEqual(self.git_out("show", "main:other.txt", cwd=self.origin), "other")
        self.assertEqual(self.git_out("show", "main:dist.js", cwd=self.origin), "kit 2\ngame 3")

    def test_main_moved_on_with_a_conflict(self):
        self.take_main()
        self.move_main("kit 3\n")
        before = self.git_out("rev-parse", "HEAD")
        with self.assertRaisesRegex(core.DispatchError, "conflict"):
            core.cmd_merge(self.sh, self.paths, "x")
        self.assertEqual((self.git_out("rev-parse", "HEAD"), self.git_out("status", "--porcelain")), (before, ""))

    def test_stale_build_is_still_refused(self):
        self.take_main(rebuild=False)
        with self.assertRaisesRegex(core.DispatchError, "failed"):
            core.cmd_merge(self.sh, self.paths, "x")
        self.assertEqual(self.git_out("show", "main:dist.js", cwd=self.origin), "kit 2\ngame 1")

    def test_foreign_branch_is_still_refused(self):
        self.take_main()
        td.git(self.wt, "checkout", "-b", "wt/other")
        with self.assertRaisesRegex(core.DispatchError, "expected run/x"):
            core.cmd_merge(self.sh, self.paths, "x")

    def test_nothing_new_after_taking_main(self):
        td.git(self.wt, "fetch", "origin")
        td.git(self.wt, "merge", "-s", "ours", "--no-commit", "origin/main")
        td.git(self.wt, "checkout", "origin/main", "--", ".")
        td.git(self.wt, "commit", "-m", "all own work is undone")
        with self.assertRaisesRegex(core.DispatchError, "no new commits"):
            core.cmd_merge(self.sh, self.paths, "x")


if __name__ == "__main__":
    unittest.main()
