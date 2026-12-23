"""Guards of an agent whose project lives in another repository: hooks from its copy, with its variables."""
import json
import os
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import dispatch_core as core  # noqa: E402
import foreign  # noqa: E402
import test_dispatch as td  # noqa: E402


class Guards(foreign.World):
    row = {"publish": ["site"]}

    def setUp(self):
        super().setUp()
        self.push(self.toys, "card", {"game/PROJECT.md": "---\nkind: web\npublish: [site, feed-draft]\nchecks: test -f ok.txt\n---\n"})
        self.run_ = self.start()
        self.copy, self.inner = Path(self.run_["worktree"]), Path(self.run_["repo_copy"])

    def bash(self, command, cwd=None, hook="git-guard", env=None):
        return self.hook(hook, "Bash", {"command": command}, cwd or self.inner, env)

    def each(self, cases, ask):
        """Refusals by case; hooks are separate processes, so four at once."""
        with ThreadPoolExecutor(4) as pool:
            return zip(cases, list(pool.map(ask, cases)))

    def test_writes_only_in_the_project(self):
        cases = (("repos/toys/game/a.js", True), ("repos/toys/work/problems/2026-12-22-lead-x.md", True), ("repos/toys/kit/kit.js", False),
                        ("repos/toys/CLAUDE.md", False), ("repos/lib/shared/x.js", False), ("tools/dispatch/policy.py", False),
                        (".claude/hooks/git-guard.py", False), ("work/problems/2026-12-22-lead-x.md", False), ("repos.json", False))
        for (rel, ok), why in self.each(cases, lambda c: self.hook("scope-guard", "Write", {"file_path": str(self.copy / c[0]), "content": "x"}, self.copy)):
            with self.subTest(rel=rel):
                self.assertEqual(why is None, ok, why)
        self.assertIsNotNone(self.hook("scope-guard", "Write", {"file_path": str(self.toys / "game/a.js")}, self.copy))
        os.symlink(self.copy / "tools", self.inner / "game/link")
        self.assertIsNotNone(self.hook("scope-guard", "Write", {"file_path": str(self.inner / "game/link/x.py")}, self.copy))

    def test_nothing_is_pushed_before_the_search_for_secrets(self):
        own = self.run_["branch"]
        cases = ("git push", "git push origin main", "git push origin HEAD:main", "git push origin wt/x:main", "git push origin --all", "git push origin $B",
                 f"git push origin HEAD:{own}", f"git push -u origin {own} 2>&1 | tail -3", f"git push --dry-run origin HEAD:{own}", f"git -C {self.inner} push origin {own}",
                 "cd ../.. && git push origin HEAD:main", f"git push https:/{'/'}toys.example/x HEAD:{own}", "git lfs push origin main", "git send-pack x HEAD:refs/heads/x")
        for command, why in self.each(cases, self.bash):
            with self.subTest(command=command):
                self.assertIn("only `dispatch merge` sends", why or "")
        brief = Path(self.run_["brief"]).read_text()
        self.assertNotRegex(brief, r"push origin HEAD|push.{0,12} only your own")
        self.assertIn("Do not push", brief)

    def test_roundabout_push_and_commit(self):
        cases = ("git -c alias.p=push p origin HEAD:main", "git config alias.p 'push origin HEAD:main'", "git send-pack x HEAD:refs/heads/main",
                 "git rebase --exec 'git push origin HEAD:main' HEAD~1", "git rebase -x 'git push origin HEAD:main' HEAD~1",
                 "git submodule foreach 'git push origin HEAD:main'", "git rebase -x true -x 'git push origin HEAD:main' HEAD~1", "git --config-env=alias.p=V p", "git subtree push --prefix x origin main",
                 f"git --git-dir={self.toys}/.git commit -m x", "git config --worktree remote.origin.pushurl /x", "git branch -dr origin/main",
                 "git fetch --refmap '+refs/heads/wt/x:refs/remotes/origin/main' origin wt/x")
        for command, why in self.each(cases, self.bash):
            with self.subTest(command=command):
                self.assertIsNotNone(why)
        for command, why in self.each(("git rebase --exec 'npm test' HEAD~1", "git branch -r", "git branch -dr origin/wt/old", "git branch -d old", "git config user.name x"), self.bash):
            with self.subTest(command=command):
                self.assertIsNone(why)

    def test_repository_that_looks_like_a_workshop(self):
        for folder in (self.inner, self.toys):
            foreign.write(folder, {"tools/dispatch/dispatch": "", "game/tools/dispatch/dispatch": ""})
        core.write_dispatcher(self.paths, "S")
        env = {"UML_STATE": str(self.paths.state)}
        for path in (self.toys / "game/a.js", self.inner / "game/a.js", self.lib / "shared/x.js"):
            self.assertIsNotNone(self.hook("edit-guard", "Write", {"file_path": str(path)}, self.hub, env), path)

    def test_damaged_list_keeps_the_dispatcher_out_of_projects(self):
        self.push(self.hub, "broken", {"repos.json": "{"})
        core.write_dispatcher(self.paths, "S")
        env = {"UML_STATE": str(self.paths.state)}
        self.assertIsNotNone(self.hook("edit-guard", "Write", {"file_path": str(self.hub / "projects/old/a.js")}, self.hub, env))

    def test_link_in_place_of_the_repository(self):
        (self.copy / "repos/toys").rename(self.copy / "repos/moved")
        os.symlink(self.copy.parent, self.copy / "repos/toys")
        self.assertIsNotNone(self.hook("scope-guard", "Write", {"file_path": str(self.copy / "tools/x.py")}, self.copy))

    def test_commit_only_in_the_repository(self):
        for where in (self.copy, self.copy / "repos/lib", self.toys, self.hub):
            self.assertIn("commit only in", self.bash("git commit -m x", where) or "")
        self.assertIsNone(self.bash("git commit -m x"))
        self.assertIsNone(self.bash(f"git -C {self.inner} commit -m x", self.copy))

    def test_gh_does_not_merge(self):
        for command, why in self.each(("gh pr merge 7", "gh pr merge 7 --squash -R me/toys", "gh pr create --fill", "gh api -X PUT repos/me/toys/pulls/7/merge",
                        "gh api repos/me/toys/merges -f base=main", "gh api graphql -f query=x", "gh release create v1", "gh repo edit --visibility public",
                        "gh -R me/toys pr merge 7", "gh workflow run deploy",
                        "gh api -iX PUT repos/me/toys/pulls/7/merge", "gh api -if base=main repos/me/toys/merges"), self.bash):
            with self.subTest(command=command):
                self.assertIsNotNone(why)
        for command, why in self.each(("gh pr view 7", "gh pr list --repo me/toys", "gh api repos/me/toys/pulls/7", "gh api -X GET --paginate repos/me/toys/pulls --jq .[].url", "gh run list", "gh api -H 'Accept: application/vnd.github+json' repos/me/toys", "gh --version"), self.bash):
            with self.subTest(command=command):
                self.assertIsNone(why)

    def test_card_opens_only_what_the_workshop_named(self):
        site, draft = self.commands()
        self.assertIsNone(self.bash(site, hook="publish-guard"))
        self.assertIn("waits for the owner's \"go\"", self.bash(draft, hook="publish-guard") or "")
        with core.edit_run(self.paths, self.run_["run_id"]) as run:
            core.policy.approve(run, ["publish"], "as a draft to the feed", to=["feed-draft"])
        self.assertIsNone(self.bash(draft, hook="publish-guard"))

    def test_no_record_or_row_closes_publishing(self):
        site, _ = self.commands()
        record = self.paths.runs / f"{self.run_['run_id']}.json"
        saved = record.read_text()
        record.unlink()
        self.assertIn("publishing is closed", self.bash(site, hook="publish-guard") or "")
        record.write_text(saved)
        self.relist(lambda d: d["projects"].clear())
        self.assertIn("publishing is closed", self.bash(site, hook="publish-guard") or "")

    def test_own_publish_description_is_not_read(self):
        self.push(self.toys, "mine", {"hub.json": json.dumps({"places": []}), "repos.json": "{}"})
        _, draft = self.commands()
        self.assertIsNotNone(self.bash(draft, hook="publish-guard"))

    def commands(self):
        """Commands of the places site and feed-draft from the made-up descriptions."""
        out = []
        for name in ("site", "feed-draft"):
            rule = foreign.demo.book().places[name]["commands"][0]
            out.append(f"npm run {rule['npm']}" if "npm" in rule else " ".join(filter(None, ["python3", rule["script"], rule.get("word"), rule.get("needs")])))
        return out

    def test_secret_is_not_written(self):
        key = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
        self.assertIsNotNone(self.hook("secret-guard", "Write", {"file_path": str(self.inner / "game/a.js"), "content": f"const k = '{key}'"}, self.inner))

    def test_dispatcher_does_not_edit_the_project(self):
        env = {"UML_STATE": str(self.paths.state)}
        core.write_dispatcher(self.paths, "S")
        for folder in (self.toys, self.inner):
            for rel, ok in (("game/a.js", False), ("CLAUDE.md", False), ("game/PROJECT.md", True), ("game/docs/backlog.md", True)):
                with self.subTest(folder=folder, rel=rel):
                    why = self.hook("edit-guard", "Write", {"file_path": str(folder / rel)}, self.hub, env)
                    self.assertEqual(why is None, ok, why)

    def test_shipped_is_looked_up_in_the_repository(self):
        import subprocess
        self.commit(self.run_, {"game/a.js": "1\n"})
        sha = self.sh.git(self.inner, "rev-parse", "HEAD")[1].strip()

        def stop():
            self.status(self.run_, state="done", shipped=sha)
            p = subprocess.run([sys.executable, "-B", str(self.copy / ".claude/hooks/status-gate.py")], text=True, capture_output=True,
                               env={**os.environ, **self.agent_env()}, input=json.dumps({"hook_event_name": "Stop", "session_id": "s", "last_assistant_message": "not verified: none"}))
            return p.stdout
        self.assertIn("is not in main", stop())
        td.git(self.inner, "push", "-q", "origin", "HEAD:main")
        self.assertEqual(stop(), "")


if __name__ == "__main__":
    unittest.main()
