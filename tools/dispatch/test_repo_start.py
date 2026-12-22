"""A project from another repository starts the way README promises. Git, copies and hooks are real."""
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import dispatch_core as core  # noqa: E402
import foreign  # noqa: E402
import test_dispatch as td  # noqa: E402


class TestStart(foreign.World):
    def test_agent_gets_the_workshop_with_the_repository_inside(self):
        run = self.start()
        copy, inner = Path(run["worktree"]), Path(run["repo_copy"])
        self.assertEqual((run["repo"]["name"], run["where"], run["scope_paths"]), ("toys", "repos/toys/game", ["repos/toys/game"]))
        self.assertEqual(inner, copy / "repos/toys")
        for there in ("tools/dispatch/dispatch", ".claude/hooks/git-guard.py", "stacks/web/CLAUDE.md", "projects/kit/k.js", "repos/toys/CLAUDE.md",
                      "repos/toys/game/ok.txt", "repos/toys/kit/kit.js", "repos/lib/shared/x.js"):
            self.assertTrue((copy / there).is_file(), there)
        for absent in ("projects/old", "repos/toys/other", "repos/lib/private"):
            self.assertFalse((copy / absent).exists(), absent)
        self.assertEqual(self.sh.git(copy, "status", "--porcelain")[1], "")
        self.assertEqual(self.sh.git(inner, "branch", "--show-current")[1].strip(), run["branch"])
        self.assertFalse(self.command().startswith("cd "), "the agent starts in the root of the copy: the rules, hooks and trust are there")
        self.assertEqual((self.agent_env()["UML_HUB"], self.agent_env()["UML_REPO"]), (str(copy), str(inner)))
        brief = Path(run["brief"]).read_text()
        for said in ("The project lives in another repository", "repos/toys/game/PROJECT.md", "`repos/toys/work/problems/"):
            self.assertIn(said, brief)

    def test_agent_sees_the_skills_of_the_project(self):
        """The session starts in the workshop, so the project's own skills are linked there; the workshop's skill of the same name wins."""
        self.push(self.toys, "skills", {"game/.claude/skills/film/SKILL.md": "film", "game/.claude/skills/dispatch/SKILL.md": "planted",
                                        "game/.claude/skills/notes.md": "not a skill"})
        self.push(self.hub, "own", {".claude/skills/dispatch/SKILL.md": "own"})
        run = self.start()
        skills = Path(run["worktree"]) / ".claude/skills"
        self.assertEqual((skills / "film/SKILL.md").read_text(), "film")
        self.assertEqual((skills / "film").resolve(), Path(run["repo_copy"]) / "game/.claude/skills/film")  # an edit on the branch is seen at once
        self.assertEqual((skills / "dispatch/SKILL.md").read_text(), "own")
        self.assertFalse((skills / "notes.md").exists())
        self.assertEqual(self.sh.git(Path(run["worktree"]), "status", "--porcelain")[1], "")

    def test_stack_hooks_run_from_the_root_of_the_copy(self):
        run = self.start()
        settings = json.loads(next(self.paths.settings.glob("*.json")).read_text())
        commands = [h["command"] for rows in settings["hooks"].values() for row in rows for h in row["hooks"] if "stacks/hook.sh" in h["command"]]
        self.assertTrue(commands)
        for c in commands:
            path = c.split('"')[1].replace("$CLAUDE_PROJECT_DIR", run["worktree"])
            self.assertTrue(Path(path).is_file(), c)
        self.assertNotIn("disableAllHooks", settings)

    def test_untrusted_or_wrong_repository_is_refused_before_anything_is_made(self):
        self.trust(self.lib)
        with self.assertRaisesRegex(core.DispatchError, r"is not trusted yet.*cd .*/toys && claude"):
            self.start()
        self.trust(self.toys)
        with self.assertRaisesRegex(core.DispatchError, "lib is not trusted yet"):
            self.start()
        self.trust(self.toys, self.lib)
        td.git(self.toys, "remote", "set-url", "--push", "origin", "/elsewhere")
        with self.assertRaisesRegex(core.DispatchError, "origin goes to /elsewhere"):
            self.start()
        self.assertEqual(self.sh.term_calls(["terminal", "create"]), [])
        self.assertFalse((self.root / "copies").exists())

    def test_card_is_required_and_cannot_widen_the_run(self):
        self.push(self.toys, "card", {"game/PROJECT.md": "---\nkind: ../../evil\nsparse_extra: [../../tools]\n---\n"})
        with self.assertRaisesRegex(core.DispatchError, "is not allowed"):
            self.start()
        self.push(self.toys, "card", {"game/PROJECT.md": "---\nkind: ../../evil\n---\n", "evil/settings.json": '{"hooks": {}}'})
        self.assertNotIn("evil", json.dumps(self.start()))
        self.push(self.toys, "card", {"game/PROJECT.md": "---\nworkspace: main\n---\n"})
        with self.assertRaisesRegex(core.DispatchError, "workspace: main"):
            self.start()
        (self.toys / "game/PROJECT.md").unlink()
        self.push(self.toys, "no card")
        with self.assertRaisesRegex(core.DispatchError, "no card game/PROJECT.md"):
            self.start()

    def test_scope_stays_inside_the_repository(self):
        for scope in ("tools", "repos/lib", "repos/toys/../lib", "projects/old", "."):
            for outside in (None, "needed"):
                with self.subTest(scope=scope, outside=outside), self.assertRaises(core.DispatchError):
                    self.start(scope=scope, outside=outside)
        with self.assertRaisesRegex(core.DispatchError, "wider"):
            self.start(scope="repos/toys/other")
        self.assertEqual(self.start(scope="repos/toys/other", outside="needed")["scope_paths"], ["repos/toys/other"])

    def test_worker_continues_the_branch_of_its_lead(self):
        lead = self.start()
        self.commit(lead, {"game/new.js": "1\n"})
        with mock.patch.dict("os.environ", {"UML_ROLE": "lead", "UML_RUN": lead["run_id"]}):
            worker = self.start(role="worker", base=lead["branch"], scope="repos/toys/game", done="test")
        self.assertTrue((Path(worker["repo_copy"]) / "game/new.js").is_file())
        self.assertEqual(worker["parent"], lead["run_id"])

    def test_helpers_stay_in_the_repository_of_the_lead(self):
        lead = self.start()
        with mock.patch.dict("os.environ", {"UML_ROLE": "lead", "UML_RUN": lead["run_id"]}):
            for project, scope in (("hub", "repos/toys/game"), ("hub", "tools"), ("old", "projects/old")):
                with self.assertRaises(core.DispatchError):
                    self.start(project, role="worker", scope=scope, done="x", outside="needed")

    def test_simultaneous_copies_with_one_name(self):
        command = [str(self.hub / "tools/worktree/new"), "--project", "game", "--name", "same"]
        both = [subprocess.Popen(command, cwd=self.hub, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
        answers = [p.communicate() for p in both]
        self.assertEqual(sorted(p.returncode for p in both), [0, 1], answers)
        self.assertTrue((self.root / "copies/same/repos/toys/game/ok.txt").is_file())
        self.assertTrue((self.root / "copies/same/tools/dispatch/dispatch").is_file())

    def test_no_row_means_the_old_way(self):
        run = self.start("old")
        self.assertEqual((run["scope_paths"], "repo" in run, "repo_copy" in run), (["projects/old"], False, False))
        self.assertTrue(self.command().startswith("cd projects/old && "))
        self.assertNotIn("UML_REPO", self.command())
        self.assertFalse((Path(run["worktree"]) / "repos").exists())
        self.push(self.hub, "no list", {"repos.json": "{}"})
        with self.assertRaisesRegex(core.DispatchError, "no project projects/game"):
            self.start()

    def test_row_wins_over_the_folder_of_the_workshop(self):
        self.push(self.hub, "old copy of the game", {"projects/game/PROJECT.md": foreign.CARD})
        self.assertEqual(self.start()["where"], "repos/toys/game")

    def test_damaged_list_closes_the_start(self):
        self.push(self.hub, "broken", {"repos.json": "{"})
        with self.assertRaisesRegex(core.DispatchError, "repos.json"):
            self.start()


if __name__ == "__main__":
    unittest.main()
