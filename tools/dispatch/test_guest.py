"""Someone else's work repository (`guest: true`): only the branch with the work leaves, nothing of ours stays there. Git, copies and hooks are real."""
import contextlib
import io
import json
import shlex
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import backlog  # noqa: E402
import cleanup  # noqa: E402
import dispatch_core as core  # noqa: E402
import foreign  # noqa: E402
import repos  # noqa: E402
import test_dispatch as td  # noqa: E402

CARD = "---\nkind: web\npublish: none\nchecks: test -f ok.txt\n---\nA work project.\n"


class TestGuest(foreign.World):
    guest = {"guest": True, "main": "develop", "branch": "feature/bot-"}

    def table(self):
        data = super().table()
        data["repos"]["toys"].update(self.guest)
        return data

    def setUp(self):
        super().setUp()
        (self.toys / "game/PROJECT.md").unlink()
        self.push(self.toys, "their repository", {".claude/settings.json": json.dumps({"attribution": {"commit": "", "pr": ""}, "hooks": {"Stop": []}})})
        subprocess.run(["git", "-C", str(self.root / "toys.git"), "symbolic-ref", "HEAD", "refs/heads/develop"], check=True)
        for args in (("branch", "-m", "main", "develop"), ("push", "-q", "origin", "develop"), ("push", "-q", "origin", ":main"),
                     ("remote", "prune", "origin"), ("checkout", "-q", "-b", "mine")):
            td.git(self.toys, *args)
        self.push(self.hub, "card", {"projects/game/PROJECT.md": CARD, "projects/game/docs/backlog.md": "## To do\n\n- **Report.** A button.\n"})

    def merge_(self, run, **kw):
        return core.cmd_merge(self.sh, self.paths, run["run_id"], **kw)

    def branches(self):
        out = subprocess.run(["git", "-C", str(self.root / "toys.git"), "branch", "--format=%(refname:short)"], capture_output=True, text=True).stdout
        return sorted(out.split())

    def test_only_the_branch_leaves_and_nothing_of_ours_is_in_it(self):
        before, own = self.log("toys", "develop"), self.sh.git(self.toys, "rev-parse", "HEAD", "develop")[1]
        run = self.start()
        copy = Path(run["worktree"])
        self.assertTrue((copy / "projects/game/PROJECT.md").is_file(), "the card is in the workshop")
        brief = Path(run["brief"]).read_text()
        for said in ("you are a guest in it", "`$UML_STATE/problems/", "projects/game/", "feature/bot-" + run["run_id"], "a person merges it into `develop`"):
            self.assertIn(said, brief)
        self.assertNotIn("repos/toys/work/problems", brief)
        self.commit(run, {"game/a.js": "1\n"}, "Add a")
        said, branch = self.merge_(run), "feature/bot-" + run["run_id"]
        self.assertIn(f"branch {branch}", said)
        self.assertEqual((self.branches(), self.log("toys", "develop")), (["develop", branch], before))
        self.assertEqual(self.log("toys", branch), ["Add a", *before], "own commits on top of their main branch, no merges")
        self.assertEqual(self.sh.git(self.toys, "diff", "--name-only", "origin/develop", f"origin/{branch}")[1].split(), ["game/a.js"])
        self.assertEqual(self.sh.git(self.toys, "rev-parse", "HEAD", "develop")[1], own, "the owner's copy is not touched")

        self.commit(run, {"game/b.js": "1\n"}, "Review")   # a remark from the pull request, and the main branch moved ahead
        self.advance("game/c.js")
        self.merge_(run)
        self.assertEqual(self.log("toys", branch)[:2], ["Review", "Add a"])
        self.status(run, state="done", shipped=self.sh.git(run["repo_copy"], "rev-parse", "HEAD")[1].strip())
        with mock.patch.dict("os.environ", {"UML_STATE": str(self.paths.state)}), mock.patch.object(cleanup.rules, "open_paths", lambda: ["/else"]):
            self.assertEqual(core.cmd_stop(self.sh, self.paths, run["run_id"], sleep=lambda s: None), "the copy is removed")

    def test_a_researcher_is_not_told_to_commit_or_send(self):
        self.relist(lambda d: d["repos"]["toys"].update(agents=["claude", "codex"]))
        for agent in ("claude", "codex"):
            run = self.start(role="research", agent=agent)
            brief = Path(run["brief"]).read_text()
            with self.subTest(agent=agent):
                self.assertIn("`CLAUDE.md`, if it is there", brief)
                self.assertIn("Rules, if they are there", brief)
                self.assertIn("go nowhere", brief)
                self.assertIn(f"{run['notes']}/PROJECT.md", brief)
                ours = brief.split("## The project lives in another repository")[1]
                for wrong in ("ommit", "merge", "push", "branch", "tools/dispatch/dispatch"):
                    self.assertNotIn(wrong, ours)
        lead = Path(self.start(agent="codex")["brief"]).read_text().split("## Paths")[1]
        self.assertNotIn("problems/", lead, "its sandbox is closed to the journal")

    def test_a_codex_researcher_does_not_see_the_tasks_of_others(self):
        self.relist(lambda d: d["repos"]["toys"].update(agents=["claude", "codex"]))
        run = self.start(role="research", agent="codex")
        words = shlex.split(self.command())
        self.assertNotIn("--sandbox", words, "Codex would ignore the closed folders")
        rights = next(w for w in words if w.startswith("permissions.reader="))
        for name in ("briefs", "reports", "status", "runs"):
            self.assertIn(f'"{self.paths.state / name}"="deny"', rights)
        for path, how in ((run["brief"], "read"), (run["report"], "write"), (run["status_file"], "write")):
            self.assertIn(f'"{path}"="{how}"', rights)
        self.assertNotIn(str(self.toys), rights, "the project's git data are readable as they are")
        self.assertIn("your own brief is open", words[-1])

    def test_connection_is_checked_by_one_command(self):
        def said():
            out = io.StringIO()
            with mock.patch.object(repos.workshop, "HUB", self.hub), contextlib.redirect_stdout(out):
                return repos.main(), out.getvalue()
        code, text = said()
        self.assertEqual(code, 0, text)
        self.assertIn("check: test -f ok.txt", text)
        (self.hub / "projects/game/PROJECT.md").unlink()
        self.push(self.hub, "no card", {})
        code, text = said()
        self.assertEqual(code, 1, text)
        self.assertIn("no card", text)

    def advance(self, name):
        other = self.root / "other"
        td.git(self.root, "clone", "-q", str(self.root / "toys.git"), "other")
        foreign.write(other, {name: "1\n"})
        for args in (("add", "-A"), ("commit", "-qm", "their work"), ("push", "-q", "origin", "develop")):
            td.git(other, *args)

    def test_sent_work_is_never_rewritten(self):
        run = self.start()
        self.commit(run, {"game/a.js": "1\n"}, "Add a")
        self.merge_(run)
        td.git(run["repo_copy"], "commit", "-q", "--amend", "-m", "Rewritten")
        with self.assertRaisesRegex(core.DispatchError, "what was sent must not be rewritten"):
            self.merge_(run)
        self.assertEqual(self.log("toys", "feature/bot-" + run["run_id"])[0], "Add a")

    def test_gates_still_work(self):
        run = self.start()
        self.commit(run, {"kit/kit.js": "2\n"})
        with self.assertRaisesRegex(core.DispatchError, "outside the scope of the run"):
            self.merge_(run)
        td.git(run["repo_copy"], "reset", "-q", "--hard", "HEAD~1")
        (Path(run["repo_copy"]) / "game/ok.txt").unlink()
        self.commit(run, {})
        with self.assertRaisesRegex(core.DispatchError, "failed"):
            self.merge_(run)
        self.assertEqual(self.branches(), ["develop"])

    def test_problem_file_in_their_repository_is_outside_the_scope(self):
        run = self.start()
        env, copy = self.agent_env(), Path(run["repo_copy"])
        for path, closed in ((copy / "work/problems/x.md", True), (copy / "game/a.js", False), (self.paths.state / "problems/x.md", False)):
            self.assertEqual(bool(self.hook("scope-guard", "Write", {"file_path": str(path)}, copy, env)), closed, path)
        self.commit(run, {"work/problems/x.md": "# X\n"})
        with self.assertRaisesRegex(core.DispatchError, "outside the scope of the run"):
            self.merge_(run)

    def test_agent_sends_nothing_itself(self):
        run = self.start()
        copy = Path(run["repo_copy"])
        for command in (f"git push origin HEAD:{run['branch']}", "git push https://x.example/a HEAD", "git push", "gh pr create --fill",
                        "gh issue create -t x", "gh gist create a.js"):
            self.assertIsNotNone(self.hook("git-guard", "Bash", {"command": command}, copy), command)
        for command in ("git commit -m x --allow-empty", "gh pr view 1", "git fetch origin"):
            self.assertIsNone(self.hook("git-guard", "Bash", {"command": command}, copy), command)

    def test_settings(self):
        self.start()
        settings = json.loads(next(self.paths.settings.glob("*.json")).read_text())
        self.assertEqual(settings["attribution"], {"commit": "", "pr": ""}, "the co-author line is as the hosts decided")
        self.assertIn("mcp__claude-artifacts", settings["permissions"]["deny"])
        self.assertNotIn("Stop\": []", json.dumps(settings))

    def test_other_companies_do_not_see_the_code(self):
        with self.assertRaisesRegex(core.DispatchError, "only claude may see"):
            self.start(agent="codex")
        self.relist(lambda d: d["repos"]["toys"].update(agents=["claude", "codex"]))
        self.assertEqual(self.start(agent="codex")["agent"], "codex")

    def test_card_is_required_in_the_workshop(self):
        (self.hub / "projects/game/PROJECT.md").unlink()
        self.push(self.hub, "no card")
        with self.assertRaisesRegex(core.DispatchError, "the workshop has no card projects/game/PROJECT.md"):
            self.start()

    def test_backlog_is_ours(self):
        self.assertIn("  - Report", backlog.summary(self.sh, self.hub, "game"))


class TestRow(unittest.TestCase):
    def test_bad_rows(self):
        for row in ({"branch": "x/"}, {"agents": ["codex"]}, {"guest": True, "branch": "../x"}, {"guest": True, "branch": "-f"}, {"main": "a b"},
                    {"guest": "yes"}, {"guest": True, "agents": [1]}):
            with self.subTest(row=row), self.assertRaises(repos.Broken):
                repos.parse(json.dumps({"repos": {"a": {"url": "u", **row}}, "projects": {}}), Path("/"))

    def test_own_repository_may_call_its_main_otherwise(self):
        home = repos.parse(json.dumps({"repos": {"a": {"url": "u", "main": "master"}}, "projects": {"p": {"repo": "a"}}}), Path("/"))["p"]
        self.assertEqual((home.tip, home.guest, home.card, home.agents), ("refs/remotes/origin/master", False, "PROJECT.md", ()))


if __name__ == "__main__":
    unittest.main()
