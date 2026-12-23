"""Secrets in the commits of a branch: no reason given for something else skips the search, and an exception is for one finding."""
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import dispatch_core as core  # noqa: E402
import foreign  # noqa: E402
import gates  # noqa: E402
import test_dispatch as td  # noqa: E402
import test_gates  # noqa: E402

KEY, OTHER = "AKIA" + "QWERTYUIOPASDFGH", "AKIA" + "ZXCVBNMASDFGHJKL"  # made up


class TestOwn(td.MergeBase):
    refused, merge, card = test_gates.TestMergeGates.refused, test_gates.TestMergeGates.merge, test_gates.TestMergeGates.card

    def codes(self, **kw) -> list[str]:
        with self.assertRaisesRegex(core.DispatchError, "looks like a secret") as said:
            self.merge(**kw)
        self.assertNotIn(KEY, str(said.exception))
        return re.findall(r"\[([0-9a-f]{10})\]", str(said.exception))

    def test_an_old_git_does_not_merge(self):
        self.commit(self.wt, "b.txt", "b\n")
        real = self.sh.git
        for said in ("git version 2.40.4", "git version 1.99.0", "", "something else"):
            def git(cwd, *args, **kw):
                return (0, said + "\n", "") if args == ("--version",) else real(cwd, *args, **kw)
            with self.subTest(said=said), mock.patch.object(self.sh, "git", git), self.assertRaisesRegex(core.DispatchError, "merge refused: git 2.41 or newer"):
                core.cmd_merge(self.sh, self.paths, "x")
        self.assertNotIn("b.txt", self.origin_log())
        for said in ("git version 2.41.0", "git version 2.54.0 (Apple Git-157)", "git version 3.0.1"):
            gates.require_git(mock.Mock(git=lambda *a: (0, said, "")), self.wt)

    def test_a_reason_for_files_outside_the_scope_does_not_skip_the_search(self):
        with core.edit_run(self.paths, "x") as run:
            run["scope_paths"] = ["projects/demo-a"]
        self.commit(self.wt, "shared.txt", "x\n")
        self.commit(self.wt, "projects/demo-a/.env", "A=1\n")
        td.git(self.wt, "rm", "-q", "projects/demo-a/.env")
        td.git(self.wt, "commit", "-qm", "remove it")
        self.refused(r"\.env — a file with keys", outside="shared library")
        self.refused(r"\.env — a file with keys", outside="checks: a new command", no_checks=True)

    def test_an_exception_is_for_one_finding(self):
        self.commit(self.wt, "projects/demo-a/a.py", f"k = '{KEY}'\n")
        code, = self.codes()
        self.commit(self.wt, "projects/demo-a/b.py", f"k = '{KEY}'\n")
        self.commit(self.wt, "projects/demo-a/a.py", f"k = '{OTHER}'\n")
        left = self.codes(not_secret={code: "made up for a test"})
        self.assertEqual((len(left), code in left), (2, False), "the same value elsewhere and another value here are other findings")
        self.merge(not_secret=dict.fromkeys([code, *left], "made up for a test"))
        self.assertEqual(set(core.load_run(self.paths, "x")["not_secret"]), {code, *left}, "it is remembered what was let through")

    def test_the_branch_does_not_excuse_itself(self):
        allow = ".claude/hooks/secret-guard.allow"
        (self.wt / allow).parent.mkdir(parents=True)
        self.commit(self.wt, allow, "AKIA\n")
        self.commit(self.wt, "a.py", f"k = '{KEY}'\n")
        with mock.patch.object(gates.secret_search, "allowed", lambda: [re.compile("AKIA")]):  # what the file in the branch's copy says
            self.codes()
        self.other_push(allow, "AKIA\n")
        td.git(self.wt, "rm", "-q", allow)
        td.git(self.wt, "commit", "-qm", "main has it")
        td.git(self.wt, "fetch", "-q", "origin")
        self.assertEqual(gates.secrets_in(self.wt, "origin/main", gates.allowed_in_main(self.wt)), {})

    def test_messages_of_commits_are_read(self):
        self.commit(self.wt, "b.txt", "b\n")
        td.git(self.wt, "commit", "-q", "--amend", "-m", f"Add b\n\nTried with {KEY}")
        self.refused("the message of a commit — AWS key")

    def test_attributes_of_the_branch_do_not_hide_text(self):
        self.commit(self.wt, ".gitattributes", "*.json -diff\n")
        self.commit(self.wt, "a.json", f'{{"k": "{KEY}"}}\n')
        self.refused("a.json — AWS key")

    def test_a_new_check_command_and_files_outside_are_two_questions(self):
        self.card("")
        td.git(self.wt, "fetch", "-q", "origin", "main")
        td.git(self.wt, "rebase", "-q", "origin/main")
        with core.edit_run(self.paths, "x") as run:
            run["scope_paths"] = ["projects/demo-a"]
        self.commit(self.wt, "projects/demo-a/PROJECT.md", "---\nkind: web\nchecks: exit 0\n---\n")
        self.refused("changes the check command", outside="the folder checks is shared")
        self.commit(self.wt, "shared.txt", "x\n")
        self.refused("outside the scope", new_checks="a new command")
        self.merge(new_checks="a new command", outside="shared.txt is needed")


class TestOwnRepository(foreign.World):
    """`--own`: the only way to the server is after the search, and it takes the checked commit alone."""

    def refs(self) -> list[str]:
        return self.sh.git(self.root / "toys.git", "for-each-ref", "--format=%(refname)")[1].split()

    def test_a_key_in_a_message_reaches_no_branch_of_the_server(self):
        run = self.start()
        self.commit(run, {"game/a.js": "1\n"}, f"Add a\n\nTried with {KEY}")
        with self.assertRaisesRegex(core.DispatchError, "the message of a commit — AWS key"):
            core.cmd_merge(self.sh, self.paths, run["run_id"])
        self.assertEqual((self.refs(), self.log("toys", "--all")), (["refs/heads/main"], ["init"]))

    def test_tags_do_not_leave_with_the_commit(self):
        run = self.start()
        self.commit(run, {"game/a.js": "1\n"}, "Add a")
        td.git(self.root, "config", "--global", "push.followTags", "true")
        td.git(run["repo_copy"], "tag", "-a", "v1", "-m", f"Tried with {KEY}", "HEAD")  # nobody has searched it
        core.cmd_merge(self.sh, self.paths, run["run_id"])
        self.assertEqual((self.refs(), self.log("toys")[0]), (["refs/heads/main"], "Add a"))


class TestGuest(foreign.World):
    def setUp(self):
        super().setUp()
        self.push(self.hub, "card", {"projects/game/PROJECT.md": "---\npublish: none\nchecks: exit 0\n---\n"})
        self.relist(lambda d: d["repos"]["toys"].update(guest=True))

    def test_the_same_for_a_guest(self):
        run = self.start()
        self.commit(run, {"game/.env": "A=1\n", "kit/kit.js": "2\n"})
        (Path(run["repo_copy"]) / "game/.env").unlink()
        self.commit(run, {}, "remove it")
        for kw in ({}, {"outside": "the kit is shared"}):
            with self.assertRaisesRegex(core.DispatchError, "game/.env — a file with keys" if kw else "outside the scope"):
                core.cmd_merge(self.sh, self.paths, run["run_id"], **kw)
        self.assertEqual(self.log("toys", "--all"), ["init"])

    def test_a_resolved_conflict_is_read(self):
        run = self.start()
        copy = Path(run["repo_copy"])
        self.commit(run, {"game/a.js": "branch\n"})
        self.push(self.toys, "main moved", {"game/a.js": "main\n", "game/old.js": f"k = '{OTHER}'\n"})
        td.git(copy, "fetch", "-q", "origin")
        core.Shell().git(copy, "merge", "origin/main")
        self.commit(run, {"game/a.js": f"k = '{KEY}'\n"}, "merge main")
        with self.assertRaisesRegex(core.DispatchError, "game/a.js — AWS key") as said:
            core.cmd_merge(self.sh, self.paths, run["run_id"])
        self.assertNotIn("old.js", str(said.exception), "what came from main is not the branch's")


if __name__ == "__main__":
    unittest.main()
