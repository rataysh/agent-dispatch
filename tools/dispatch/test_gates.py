"""The dispatcher by the card: the start (scope), the merge gates, "silent"."""
import datetime as dt
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import test_dispatch as td  # noqa: E402


class TestStartScope(td.Base):
    def command(self):
        return self.sh.term_calls(["terminal", "create"])[-1][-2]

    def test_default_and_given_scope_reach_the_agent(self):
        run = self.start()
        self.assertEqual(run["scope_paths"], ["projects/demo-a"])
        self.assertIn("UML_SCOPE=projects/demo-a ", self.command())
        self.assertIn("UML_PROJECT=demo-a ", self.command())
        self.assertIn(f"UML_STATE={self.paths.state} ", self.command())
        (self.hub / "work").mkdir()
        run = self.start(scope="projects/demo-a/src, work/problems")
        self.assertEqual(run["scope_paths"], ["projects/demo-a/src", "work/problems"])

    def test_prose_or_foreign_scope_refused(self):
        for scope in ("only the victory screen", "/etc", "projects/../..", "projects/demo-a/*", "projects/demo-a;x", " , "):
            with self.subTest(scope=scope), self.assertRaisesRegex(core.DispatchError, "--scope"):
                self.start(scope=scope)
        self.assertEqual(self.sh.term_calls(["terminal", "create"]), [])

    def test_bad_card_refused(self):
        (self.hub / "projects/demo-a/PROJECT.md").write_text("---\npublish: [prod]\n---\n")
        with self.assertRaisesRegex(core.DispatchError, "publish: prod"):
            self.start()


class TestMergeGates(td.MergeBase):
    def card(self, text):
        self.other_push("projects/demo-a/PROJECT.md", f"---\nkind: web\nchecks: test -f ok.txt\n{text}\n---\n")

    def merge(self, **kw):
        return core.cmd_merge(self.sh, self.paths, "x", **kw)

    def refused(self, why, **kw):
        before = self.origin_log()
        with self.assertRaisesRegex(core.DispatchError, why):
            self.merge(**kw)
        self.assertEqual(self.origin_log(), before)

    def test_branch_cannot_loosen_its_own_card(self):
        self.card("validate: true")
        td.git(self.wt, "fetch", "origin", "main")
        td.git(self.wt, "rebase", "origin/main")
        self.commit(self.wt, "projects/demo-a/PROJECT.md", "---\nkind: web\nvalidate: false\nchecks: test -f ok.txt\n---\n")
        self.refused("there is no independent validation")

    def test_answer_go_opens_merge(self):
        core.cmd_show_first(self.paths, "x", "show me first")
        self.commit(self.wt, "b.txt", "b\n")
        self.write_status("x", needs_owner="merge the \"storm\" mode · yes or changes · merge")
        core.cmd_inbox(self.paths)
        core.cmd_answer(self.sh, self.paths, 1, "go")
        self.merge()
        self.assertIn("b.txt", self.origin_log())

    def test_files_outside_scope(self):
        run = core.load_run(self.paths, "x")
        run["scope_paths"] = ["projects/demo-a"]
        core.save_run(self.paths, run)
        self.commit(self.wt, "b.txt", "b\n")
        self.refused("outside the scope of the run.*b.txt")
        self.merge(outside="the game needs this shared edit")
        self.assertEqual(core.load_run(self.paths, "x")["outside"], "the game needs this shared edit")

    def test_rename_out_of_scope_is_seen(self):
        run = core.load_run(self.paths, "x")
        run["scope_paths"] = ["projects/demo-a"]
        core.save_run(self.paths, run)
        td.git(self.wt, "mv", "a.txt", "projects/demo-a/a.txt")
        td.git(self.wt, "commit", "-m", "move")
        self.refused("a.txt")

    def test_strict_project_needs_validator(self):
        self.card("validate: true")
        self.commit(self.wt, "b.txt", "b\n")
        self.refused("there is no independent validation")

    def narrow(self, **kw):
        with core.edit_run(self.paths, "x") as run:
            run.pop("scope_outside")
            run.update(kw)

    def test_scope_of_the_run_cannot_exceed_the_card_in_main(self):
        self.narrow(scope_paths=["projects/demo-a", "projects/demo-b"])
        self.other_push("a2.txt", "x\n")
        (self.wt / "projects/demo-b").mkdir()
        self.commit(self.wt, "projects/demo-b/a.js", "x\n")
        self.refused("outside the scope of the run.*projects/demo-b/a.js")
        (self.wt / "projects/demo-a/PROJECT.md").write_text("---\nkind: web\nchecks: test -f ok.txt\nsparse_extra: [projects/demo-b]\n---\n")
        self.commit(self.wt, "projects/demo-a/b.js", "x\n")
        self.refused("outside the scope of the run.*projects/demo-b/a.js")  # its own branch does not widen the card
        self.merge(outside="the dispatcher decided so")

    def test_old_run_inside_the_card_still_merges(self):
        self.card("sparse_extra: [projects/demo-kit]")
        self.narrow(scope_paths=["projects/demo-a", "projects/demo-kit"])
        (self.wt / "projects/demo-kit").mkdir()
        self.commit(self.wt, "projects/demo-kit/a.js", "x\n")
        self.merge()

    def test_branch_card_is_checked(self):
        for text, why in (("strictness: strict\nvalidate: false", "strict needs validate: true"),
                          ("<<<<<<< HEAD", "unclear line"), ("validate: maybe", "validate: maybe")):
            with self.subTest(text=text):
                self.commit(self.wt, "projects/demo-a/PROJECT.md", f"---\nkind: web\nchecks: test -f ok.txt\n{text}\n---\n")
                self.refused(f"card projects/demo-a/PROJECT.md in the branch.*{why}")
        self.commit(self.wt, "projects/demo-a/PROJECT.md", "---\nkind: web\nchecks: test -f ok.txt\nstrictness: prototype\nvalidate: true\n---\n")
        self.merge()

    def test_foreign_card_of_the_branch_is_checked_and_own_is_not_deleted(self):
        (self.wt / "projects/new").mkdir()
        self.commit(self.wt, "projects/new/PROJECT.md", "---\nstrictness: strict\n---\n")
        self.refused("projects/new/PROJECT.md in the branch")
        td.git(self.wt, "reset", "--hard", "HEAD~1")
        td.git(self.wt, "rm", "projects/demo-a/PROJECT.md")
        td.git(self.wt, "commit", "-m", "rm")
        self.refused("deletes the card")

    def test_damaged_card_in_main_closes_merge(self):
        self.commit(self.wt, "b.txt", "b\n")
        good = "---\nkind: web\nchecks: test -f ok.txt\n---\n"
        for text in ("", "plain text\n", "---\nkind: web\n", "---\nkind: web\nvalidate false\n---\n",
                     "---\nvalidate: false\nvalidate: true\n---\n"):
            with self.subTest(text=text):
                self.other_push("projects/demo-a/PROJECT.md", text)
                self.refused("PROJECT.md in main is damaged.*repair it")
                self.other_push("projects/demo-a/PROJECT.md", good)
        self.merge()

    def test_card_that_is_not_utf8_or_gone_closes_merge(self):
        self.commit(self.wt, "b.txt", "b\n")
        other = Path(self.tmp.name) / "other"
        self.other_push("z.txt", "z\n")
        (other / "projects/demo-a/PROJECT.md").write_bytes(b"---\nkind: \xff\xfe\n---\n")
        self.commit(other, "z2.txt", "z\n")
        td.git(other, "push", "origin", "main")
        self.refused("UTF-8")
        td.git(other, "rm", "projects/demo-a/PROJECT.md")
        self.commit(other, "z3.txt", "z\n")
        td.git(other, "push", "origin", "main")
        self.refused("it has no card projects/demo-a/PROJECT.md")

    def test_new_project_is_judged_by_its_branch(self):
        self.narrow(project="fresh", scope_paths=["projects/fresh"])
        (self.wt / "projects/fresh").mkdir()
        self.commit(self.wt, "projects/fresh/PROJECT.md", "---\nkind: web\nchecks: 'true'\n---\n")
        self.merge()

    def test_hygiene_errors_stop_the_merge(self):
        self.other_push("tools/repo-hygiene/check.py", "import sys\nprint('broken link', *sys.argv[1:])\nsys.exit(1)\n")
        self.commit(self.wt, "b.txt", "b\n")
        self.refused("(?s)repo-hygiene.*broken link --base refs/remotes/origin/main --merge --root")
        self.narrow(project="hub", scope_paths=["."])
        td.git(self.wt, "rebase", "origin/main")
        mark = Path(self.tmp.name) / "ran"
        self.commit(self.wt, "tools/repo-hygiene/check.py", f"open({str(mark)!r}, 'w')\n")
        self.refused("broken link", outside="hygiene check", no_checks=True)
        self.assertFalse(mark.exists(), "the check from the branch did not run")

    def test_branch_does_not_choose_its_checks(self):
        self.card("")
        td.git(self.wt, "fetch", "origin", "main")
        td.git(self.wt, "rebase", "origin/main")
        mark = Path(self.tmp.name) / "ran"
        self.commit(self.wt, "projects/demo-a/PROJECT.md", f"---\nkind: web\nchecks: touch {mark}\n---\n")
        self.refused("changes the check command: was `test -f ok.txt`")
        self.refused("changes the check command", outside="files outside the scope")
        self.assertFalse(mark.exists())
        self.refused("changes the check command", outside="checks: a new command")
        self.merge(new_checks="a new command")
        self.assertTrue(mark.exists(), "the one the dispatcher accepted")

    def test_secrets_written_by_bash_stop_the_merge(self):
        key = "AKIA" + "QWERTYUIOPASDFGH"
        self.commit(self.wt, "projects/demo-a/a.py", f"k = '{key}'\n")
        self.commit(self.wt, "projects/demo-a/a.py", "k = 0\n")
        before = self.origin_log()
        with self.assertRaises(core.DispatchError) as e:
            self.merge()
        self.assertIn("projects/demo-a/a.py — AWS key", str(e.exception))
        self.assertNotIn(key, str(e.exception))
        self.assertEqual(self.origin_log(), before)

    def test_files_of_keys_stop_the_merge(self):
        self.commit(self.wt, "projects/demo-a/deploy.pem", "x\n")
        self.refused("deploy.pem — a file with keys")

    def test_old_secret_in_main_is_not_the_branch(self):
        self.other_push("projects/demo-a/old.py", "k = '" + "AKIA" + "QWERTYUIOPASDFGH'\n")
        self.commit(self.wt, "projects/demo-a/b.txt", "+++ b/x\n")
        self.merge()


class TestSilent(td.Base):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ)  # the default threshold, even if the environment sets one
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("UML_SILENT_MIN", None)

    def test_reported_once_until_it_moves(self):
        run = self.start()
        t0 = dt.datetime.fromisoformat(run["started"]).timestamp()
        agent = {"paneKey": "tab1:leaf1", "state": "working", "updatedAt": t0 * 1000}
        snap = {"terminals": {"own_1": {"handle": "own_1", "paneKey": "tab1:leaf1"}}, "agents": [agent]}
        seen = {}

        def events(minutes):
            return core.detect_events(self.paths, snap, seen, now=t0 + minutes * 60)

        self.assertEqual(events(11), [])
        self.assertIn("silent for 13 min", events(13)[0])
        self.assertEqual(events(20), [])
        agent["updatedAt"] = (t0 + 21 * 60) * 1000
        self.assertEqual(events(22), [])
        self.assertIn("silent for", events(40)[0])
        with mock.patch.dict(os.environ, {"UML_SILENT_MIN": "60"}):
            seen.clear()
            self.assertEqual(events(45), [])

    def test_fresh_status_or_finished_turn_is_not_silence(self):
        run = self.start()
        t0 = dt.datetime.fromisoformat(run["started"]).timestamp()
        agent = {"paneKey": "tab1:leaf1", "state": "working", "updatedAt": t0 * 1000}
        snap = {"terminals": {"own_1": {"handle": "own_1", "paneKey": "tab1:leaf1"}}, "agents": [agent]}
        self.write_status(run["run_id"])
        os.utime(self.paths.status / f"{run['run_id']}.md", (t0 + 1800, t0 + 1800))
        self.assertEqual(core.detect_events(self.paths, snap, {}, now=t0 + 1860), [])
        agent["state"] = "done"
        self.assertFalse([e for e in core.detect_events(self.paths, snap, {}, now=t0 + 9000) if "silent" in e])


if __name__ == "__main__":
    unittest.main()
