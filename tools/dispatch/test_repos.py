"""A project from another repository goes the whole way: start, question, answer, merge, cleanup. Git, copies and hooks are real."""
import json
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import backlog  # noqa: E402
import cleanup  # noqa: E402
import dispatch_core as core  # noqa: E402
import foreign  # noqa: E402
import test_dispatch as td  # noqa: E402


class TestMerge(foreign.World):
    def merge_(self, run, **kw):
        return core.cmd_merge(self.sh, self.paths, run["run_id"], **kw)

    def refused(self, run, why, **kw):
        before = self.log("toys")
        with self.assertRaisesRegex(core.DispatchError, why):
            self.merge_(run, **kw)
        self.assertEqual(self.log("toys"), before)

    def test_question_answer_merge_and_cleanup(self):
        run, hub_before = self.start(), self.log("hub")
        self.commit(run, {"game/storm.js": "1\n"}, "storm")
        self.status(run, needs_owner="the storm's colour · blue/grey · blue")
        self.assertEqual(core.cmd_inbox(self.paths)[1], "**1** · decide · game: the storm's colour → go 1: blue")
        core.cmd_answer(self.sh, self.paths, 1, "go")
        self.assertIn("as recommended: blue", self.sh.term_calls(["terminal", "send"])[-1][-3])
        sha = self.merge_(run)
        self.assertEqual((self.log("toys")[0], self.log("hub")), ("storm", hub_before))
        self.assertTrue((self.toys / "game/storm.js").is_file(), "the repository's main copy is fast-forwarded")
        saved = core.load_run(self.paths, run["run_id"])
        self.assertEqual((saved["state"], saved["merged"][:10]), ("merged", sha.split("\n")[0]))
        self.status(run, state="done", shipped=sha)
        with mock.patch.dict("os.environ", {"UML_STATE": str(self.paths.state)}), mock.patch.object(cleanup.rules, "open_paths", lambda: ["/else"]):
            self.assertIn("remove ", cleanup.preview(self.paths, {"terminals": {}, "agents": []})[0])
            self.assertEqual(core.cmd_stop(self.sh, self.paths, run["run_id"], sleep=lambda s: None), "the copy is removed")
        self.assertFalse(Path(run["worktree"]).exists())
        for repo in (self.toys, self.lib, self.hub):
            self.assertEqual(len(self.sh.git(repo, "worktree", "list")[1].splitlines()), 1)
            self.assertNotIn("wt/", self.sh.git(repo, "branch")[1])

    def test_scope_gate(self):
        run = self.start()
        self.commit(run, {"kit/kit.js": "2\n"})
        self.refused(run, "outside the scope of the run .*repos/toys/kit/kit.js")
        self.merge_(run, outside="shared")
        self.assertEqual(self.log("toys")[0], "work")

    def test_problem_file_goes_to_the_repository(self):
        run = self.start()
        self.commit(run, {"work/problems/2026-12-22-lead-x.md": "# X\n\n**Protection:** none\nprotection_state: impossible a test\n"})
        self.merge_(run)

    def test_red_checks_and_lost_card(self):
        run = self.start()
        (Path(run["repo_copy"]) / "game/ok.txt").unlink()
        self.commit(run, {})
        self.refused(run, "check `test -f ok.txt` failed")
        (Path(run["repo_copy"]) / "game/PROJECT.md").unlink()
        self.commit(run, {"game/ok.txt": "ok\n"})
        self.refused(run, "deletes the card game/PROJECT.md")

    def test_hygiene_of_the_workshop_is_used(self):
        run = self.start()
        self.commit(run, {"tools/repo-hygiene/check.py": "print('ok')\n", "game/CLAUDE.md": "# game — a game\n\n[none](nowhere.md)\n"})
        self.refused(run, "broken-link", outside="its own tool")

    def test_agent_cannot_replace_the_checks_of_the_workshop(self):
        run = self.start()
        foreign.write(Path(run["worktree"]), {"tools/repo-hygiene/check.py": "import sys; sys.exit(0)\n"})
        self.commit(run, {"game/CLAUDE.md": "# game — a game\n\n[none](nowhere.md)\n", "projects/deferred.txt": "*\n"})
        self.refused(run, "broken-link", outside="its own deferral")

    def test_tag_named_like_main_hides_nothing(self):
        run = self.start()
        self.commit(run, {"kit/kit.js": "2\n"})
        td.git(run["repo_copy"], "tag", "origin/main", "HEAD")
        self.commit(run, {"game/a.js": "1\n"})
        self.refused(run, "outside the scope of the run .*repos/toys/kit/kit.js")

    def test_only_the_checked_commit_goes_to_main(self):
        run = self.start()
        self.commit(run, {"game/a.js": "1\n"})
        checks = core.run_checks

        def late(*args):
            checks(*args)
            self.commit(run, {"kit/kit.js": "2\n"})
        with mock.patch.object(core, "run_checks", late):
            self.refused(run, "a new commit appeared")

    def test_push_address_of_the_copy_is_compared(self):
        run = self.start()
        self.commit(run, {"game/a.js": "1\n"})
        td.git(run["repo_copy"], "config", "extensions.worktreeConfig", "true")
        td.git(run["repo_copy"], "config", "--worktree", "remote.origin.pushurl", str(self.root / "lib.git"))
        self.refused(run, "push from the copy goes to .*lib.git")
        td.git(run["repo_copy"], "config", "--worktree", "--unset", "remote.origin.pushurl")
        td.git(run["repo_copy"], "config", f"url.{self.root / 'lib.git'}.pushInsteadOf", str(self.root / "toys.git"))
        self.refused(run, "replace addresses")
        self.assertEqual(self.log("lib"), ["init"])

    def test_run_never_falls_back_to_the_workshop(self):
        run = self.start()
        self.commit(run, {"game/a.js": "1\n"})
        hub_before = self.log("hub")
        for change in (lambda d: d["projects"].clear(), lambda d: d["projects"]["game"].update(folder="other"),
                       lambda d: d["repos"]["toys"].update(url=str(self.root / "lib.git"))):
            self.relist(change)
            self.refused(run, "is now different or gone")
        self.relist(lambda d: None)
        td.git(self.toys, "remote", "set-url", "origin", str(self.root / "lib.git"))
        self.refused(run, "origin goes to")
        self.assertEqual([x for x in self.log("hub") if x != "repos"], hub_before)

    def test_started_before_the_row_ends_in_the_workshop(self):
        self.relist(lambda d: d["projects"].clear())
        self.push(self.hub, "game lives here", {"projects/game/PROJECT.md": foreign.CARD, "projects/game/ok.txt": "ok\n"})
        run = self.start()
        self.relist(lambda d: None)
        foreign.write(Path(run["worktree"]), {"projects/game/a.js": "1\n"})
        td.git(run["worktree"], "add", "-A")
        td.git(run["worktree"], "commit", "-qm", "here")
        with mock.patch.object(core.gates, "require_hygiene"):  # the made-up workshop is built without some of the documents
            core.cmd_merge(self.sh, self.paths, run["run_id"])
        self.assertEqual(self.log("hub")[0], "here")

    def test_each_repository_has_its_own_queue(self):
        run = self.start()
        self.commit(run, {"game/a.js": "1\n"})
        with core.file_lock(self.paths.state / "merge-toys.lock"):
            with self.assertRaises(core.Busy):
                self.merge_(run, lock_wait=0)
        with core.file_lock(self.paths.state / "merge.lock"):
            self.merge_(run, lock_wait=0)

    def test_unmerged_or_forgotten_work_keeps_the_copy(self):
        run = self.start()
        self.commit(run, {"game/a.js": "1\n"})
        with mock.patch.dict("os.environ", {"UML_STATE": str(self.paths.state)}), mock.patch.object(cleanup.rules, "open_paths", lambda: ["/else"]):
            self.assertIn("neither in main", core.cmd_stop(self.sh, self.paths, run["run_id"], sleep=lambda s: None))
            self.assertTrue((Path(run["repo_copy"]) / "game/a.js").is_file())
            td.git(run["repo_copy"], "push", "-q", "origin", run["branch"])
            foreign.write(Path(run["worktree"]) / "repos", {"forgot-ß.txt": "x\n"})
            self.assertIn("the copy is removed", core.cmd_stop(self.sh, self.paths, run["run_id"], sleep=lambda s: None))
        self.assertEqual((self.paths.state / "kept" / run["run_id"] / "repos/forgot-ß.txt").read_text(), "x\n")

    def test_standalone_gc_keeps_copies_of_running_agents(self):
        run = self.start()
        with mock.patch.dict("os.environ", {"UML_STATE": str(self.paths.state)}):
            for repo in (self.toys, self.lib, self.hub):
                tree = cleanup.rules.list_worktrees(repo)[1]
                cleanup.rules.judge(repo, tree, Path("/"), time.time() + 10 ** 6, True, ["/else"])
                self.assertIn(cleanup.rules.Keep.RUN_OPEN, tree.keep, repo)
                self.assertEqual(cleanup.rules.Keep.NESTED in tree.keep, repo != self.hub)
        self.assertTrue(Path(run["worktree"]).is_dir())

    def test_all_parts_go_or_none(self):
        run = self.start()
        foreign.write(Path(run["repo_copy"]), {".gitignore": "*.log\n"})
        self.commit(run, {"game/a.log": "new\n"})
        td.git(run["repo_copy"], "push", "-q", "origin", run["branch"])
        foreign.write(self.paths.state / "kept" / f"{run['run_id']}-toys", {"game/a.log": "other\n"})
        with mock.patch.dict("os.environ", {"UML_STATE": str(self.paths.state)}), mock.patch.object(cleanup.rules, "open_paths", lambda: ["/else"]):
            self.assertIn("another file is already saved", core.cmd_stop(self.sh, self.paths, run["run_id"], sleep=lambda s: None))
        for part in ("", "repos/toys", "repos/lib"):
            self.assertTrue((Path(run["worktree"]) / part / ".git").exists(), part)

    def test_damaged_list_leaves_own_backlogs(self):
        self.push(self.hub, "broken", {"repos.json": "{"})
        out = backlog.summary(self.sh, self.hub)
        self.assertIn("are not shown", out[0])
        self.assertIn("## old · no backlog", out)

    def test_backlog_comes_from_the_repository(self):
        out = backlog.summary(self.sh, self.hub)
        self.assertIn("  - Storm", out)
        self.assertIn("## old · no backlog", out)


if __name__ == "__main__":
    unittest.main()
