"""The scope before the start: what the task names and the run may not write is said before anything is made; a running agent's scope is widened only by the dispatcher."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import dispatch_core as core  # noqa: E402
import foreign  # noqa: E402
import reach  # noqa: E402
from test_launch import Start  # noqa: E402

CARD = foreign.CARD.replace("ok.txt", "PROJECT.md")
# the shape of real tasks, names made up
HOP = ("One more round of improvements of the game. The person: \"it can be published already, but let us do one more round\".\n"
       "The way of working: as it was done in the project `van`, look at its reports. The game: `repos/toys/projects/hop`.")
NIGHT = "Night: 3-5 new web games, one after another, on the shared kit (`repos/toys/projects/kit`), private links in the morning."
FLOP = "The two bubbles are not clear; then ready for the site: title, cover, icon. NOT to the site before the owner's yes. https://x.example/projects/van"
PUT = "Publish the hop game to the site: the ready line is in projects/hop/PROJECT.md. The other games open as before."


class Toys(foreign.World):
    """Several projects of one repository, one of them is the site."""

    def setUp(self):
        super().setUp()
        self.push(self.toys, "projects", {f"projects/{n}/{f}": t for n in ("hop", "van", "kit", "toy-site", "tug") for f, t in (("PROJECT.md", CARD), ("a.js", "1\n"))})
        self.push(self.toys, "kit for all", {"projects/hop/PROJECT.md": CARD.replace("publish: none", "publish: none\nsparse_extra: [projects/kit]")})
        self.push(self.hub, "site", {"publish/site.json": json.dumps({"places": {"site": {"title": "the site", "phrase": "to the site", "words": "site", "commands": [{"script": "deploy.mjs", "folder": "toy-site"}]}}}),
                                     "hub.json": json.dumps({"places": ["publish/site.json"], "words": []})})
        self.addCleanup(core.targets.use, core.targets.current())
        core.targets.use(core.places.load(self.hub))

    def table(self):
        data = super().table()
        data["projects"].update({n: {"repo": "toys", "folder": f"projects/{n}"} for n in ("hop", "van", "kit", "toy-site", "tug")})
        return data

    def go(self, text, project="hop", **kw):
        self.task.write_text(text)
        return self.start(project, **kw)

    def refused(self, why, text, **kw):
        with self.assertRaisesRegex(core.DispatchError, why) as e:
            self.go(text, **kw)
        self.assertEqual((core.load_runs(self.paths), (self.root / "copies").exists()), ([], False), "refused before anything is made")
        return str(e.exception)

    def p(self, *names):
        return [f"repos/toys/projects/{n}" for n in names]


class TestTasks(Toys):
    def test_the_game_that_may_be_published_gets_the_folder_of_the_site(self):
        said = self.refused(r"--add van.*--only-read van", HOP)
        self.assertNotIn("--add toy-site", said)
        run = self.go(HOP, only_read=["van"])
        self.assertEqual(run["scope_paths"], self.p("hop", "kit", "toy-site"))
        for name in ("van", "toy-site", "kit"):
            self.assertTrue((Path(run["repo_copy"]) / f"projects/{name}/a.js").is_file(), name)
        self.assertFalse((Path(run["repo_copy"]) / "projects/tug").exists())
        self.assertIn("toy-site", Path(run["brief"]).read_text())
        self.commit(run, {"projects/toy-site/a.js": "2\n", "projects/hop/a.js": "2\n"})
        core.cmd_merge(self.sh, self.paths, run["run_id"])

    def test_a_scope_given_by_hand_is_not_changed_but_what_is_missing_is_named(self):
        self.refused("toy-site", HOP, scope="repos/toys/projects/hop", only_read=["van"])
        run = self.go(HOP, scope="repos/toys/projects/hop", only_read=["van"], add=["toy-site"])
        self.assertEqual(run["scope_paths"], self.p("hop", "toy-site"))
        self.assertEqual(self.go(HOP, scope="repos/toys/projects/hop", only_read=["all"])["scope_paths"], self.p("hop"))

    def test_ready_for_the_site(self):
        self.assertEqual(self.go(FLOP)["scope_paths"], self.p("hop", "kit", "toy-site"))

    def test_the_site_gets_the_game_it_publishes(self):
        self.assertEqual(self.go(PUT, "toy-site")["scope_paths"], self.p("toy-site", "hop"))

    def test_an_ordinary_task_and_a_word_that_is_also_a_project(self):
        for text in ("The van in the second level is too fast.", "The game lives beside the others in repos/toys/projects/<name>, see projects/.", "See https://x.example/projects/van and ~/reports/toy-site-1225-1.md"):
            self.assertEqual(self.go(text)["scope_paths"], self.p("hop", "kit"), text)

    def test_another_repository_and_an_unknown_folder(self):
        self.refused("another repository", "Take the sounds from repos/lib2/private.")
        self.refused("projects/nosuch", "Put it into projects/nosuch.")


class TestNewProject(Toys):
    def test_new_games_get_new_folders_and_not_the_old_ones(self):
        run = self.go(NIGHT, "kit")
        copy = Path(run["repo_copy"])
        for path, ok in (("projects/tetris/a.js", True), ("projects/kit/a.js", True), ("projects/tug/a.js", False), ("projects/TUG/a.js", False), ("projects/a.js", False), ("docs/a.md", False)):
            self.assertEqual(self.hook("scope-guard", "Write", {"file_path": str(copy / path)}, copy) is None, ok, path)
        foreign.write(copy, {"projects/tetris/a.js": "1\n"})
        self.assertEqual(subprocess.run(["git", "-C", str(copy), "add", "projects/tetris"], capture_output=True).returncode, 0, "git takes the new folder without --sparse")
        self.commit(run, {})
        core.cmd_merge(self.sh, self.paths, run["run_id"])

    def test_the_merge_keeps_the_old_ones_closed(self):
        run = self.go(NIGHT, "kit")
        self.commit(run, {"projects/tug/b.js": "1\n"})
        with self.assertRaisesRegex(core.DispatchError, "outside the scope"):
            core.cmd_merge(self.sh, self.paths, run["run_id"])

    def test_by_hand(self):
        self.refused("--new-project", NIGHT, project="kit", scope="repos/toys/projects/kit")
        self.assertEqual(self.go("Make it.", "kit", new_project=True)["new_in"]["in"], "repos/toys/projects")
        self.assertNotIn("new_in", self.go("A new level of the game.", "kit"))


class TestWiden(Toys):
    def test_the_dispatcher_widens_a_running_agent(self):
        run = self.go("Make it.")
        copy = Path(run["repo_copy"])
        target = {"file_path": str(copy / "projects/tug/a.js")}
        self.assertIn("outside your write scope", self.hook("scope-guard", "Edit", target, copy))
        said = reach.widen(self.sh, self.paths, run["run_id"], ["tug"], "the sign is there")
        self.assertIn("tug", said)
        self.assertIsNone(self.hook("scope-guard", "Edit", target, copy), "with the variables it was started with")
        self.assertTrue((copy / "projects/tug/a.js").is_file())
        self.assertIn("the sign is there", " ".join(self.sh.term_calls(["terminal", "send"])[-1]))
        now = core.load_run(self.paths, run["run_id"])
        self.assertEqual((now["scope_paths"], now.get("approvals")), (self.p("hop", "kit", "tug"), None))
        self.commit(run, {"projects/tug/a.js": "2\n"})
        core.cmd_merge(self.sh, self.paths, run["run_id"])

    def test_not_out_of_the_repository_and_not_without_a_reason(self):
        run = self.go("Make it.")["run_id"]
        for paths, why in ((["repos/lib/shared"], "x"), (["tools"], "x"), (["../x"], "x"), (["repos/toys"], "x"), (["tug"], " "), (["hop"], "x"), ([], "x")):
            with self.subTest(paths=paths), self.assertRaises(core.DispatchError):
                reach.widen(self.sh, self.paths, run, paths, why)
        core.cmd_reject(self.paths, run, "no")
        self.assertRaisesRegex(core.DispatchError, "finished", reach.widen, self.sh, self.paths, run, ["tug"], "x")


class TestAgent(Start):
    def test_an_agent_does_not_widen_anything(self):
        run = self.start()
        self.as_agent(run)
        for cmd, args in (("scope", {"add": ["tools"]}), ("start", {"add": ["tools"]}), ("start", {"new_project": True})):
            self.assertRaisesRegex(core.DispatchError, "dispatcher", core.require_dispatcher, cmd, args, self.paths)
        p = subprocess.run([sys.executable, str(HERE / "dispatch"), "scope", run["run_id"], "--add", "tools", "why"], env={**os.environ, "UML_STATE": str(self.paths.state)}, capture_output=True, text=True)
        self.assertEqual((p.returncode, "dispatcher" in p.stderr), (1, True), p.stderr)
        with self.assertRaisesRegex(core.DispatchError, "dispatcher"):
            core.cmd_start(self.sh, self.paths, "demo-a", "T", str(self.task), role="worker", scope="projects/demo-a/src", done="x", add=["demo-b"])

    def test_projects_of_the_workshop_itself(self):
        self.task.write_text("Change projects/demo-b too.")
        with self.assertRaisesRegex(core.DispatchError, "demo-b"):
            self.start()
        run = core.cmd_start(self.sh, self.paths, "demo-a", "T", str(self.task), add=["demo-b"])
        self.assertEqual(run["scope_paths"], ["projects/demo-a", "projects/demo-kit", "projects/demo-b"])
        self.as_agent(run)
        self.assertTrue(self.worker("projects/demo-b/src"), "its helpers may work there")


if __name__ == "__main__":
    unittest.main()
