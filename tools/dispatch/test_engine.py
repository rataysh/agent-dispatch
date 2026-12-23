"""The plugin: the tool, the personal and the projects apart; an update and a rollback; who is the dispatcher; the switch."""
import json
import os
import sys
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import dispatch_core as core  # noqa: E402
import engine  # noqa: E402
import foreign  # noqa: E402
import installed  # noqa: E402
import personal  # noqa: E402
import switch  # noqa: E402
import workshop  # noqa: E402

NAME = workshop.BASE


class TestEngine(installed.Installed):
    def test_the_personal_has_no_way_out(self):
        (self.mine / "docs/secret-plan.md").write_text("mine\n")
        engine.sync(self.engine)
        self.assertEqual(self.sh.git(self.engine, "show", "origin/main:docs/secret-plan.md")[1], "mine\n")
        self.assertEqual(self.sh.git(self.engine, "remote", "-v")[1].split()[1::3], [str(self.engine)] * 2)
        self.assertFalse((self.mine / ".git").exists())
        self.assertEqual([p for p in self.source.rglob("*secret-plan*")], [])

    def test_only_texts_of_known_places_and_the_tool_wins(self):
        for rel, text in {"notes/x.md": "x", "projects/a/key.pem": "k", "projects/a/PROJECT.md": "a", "docs/x.py": "p"}.items():
            (self.mine / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.mine / rel).write_text(text)
        (self.mine / "docs/link.md").symlink_to(self.root / "gitconfig")
        engine.sync(self.engine)
        have = self.sh.git(self.engine, "ls-files")[1].split()
        self.assertIn("projects/a/PROJECT.md", have)
        for absent in ("notes/x.md", "projects/a/key.pem", "docs/x.py", "docs/link.md"):
            self.assertNotIn(absent, have)
        (self.mine / "projects/a/PROJECT.md").unlink()
        engine.sync(self.engine)
        self.assertFalse((self.engine / "projects/a").joinpath("PROJECT.md").exists())

    def test_a_name_with_a_line_break_comes_and_goes(self):
        names = ("docs/cr\r.md", "docs/lf\n.md", "docs/crlf\r\n.md")
        for name in names:
            (self.mine / name).write_text(name)
        engine.sync(self.engine)
        engine.build(self.engine, None, "")
        for name in names:
            self.assertEqual((self.engine / name).read_bytes(), name.encode())
            (self.mine / name).unlink()
        engine.sync(self.engine)
        self.assertEqual([p.name for p in (self.engine / "docs").iterdir()], ["backlog.md"])

    def test_own_stacks_hooks_and_skills_reach_the_agent(self):
        """A workshop with rules of its own moves in whole: a stack, a hook from hub-settings.json, a skill, publishing places."""
        hook = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "sh \"$CLAUDE_PROJECT_DIR/../../stacks/hook.sh\" game/hooks/no.py"}]}]}}
        mine = {"stacks/game/CLAUDE.md": "# Game rules\n", "stacks/game/settings.json": json.dumps(hook), "stacks/game/hooks/no.py": "import sys; sys.exit(2)\n",
                "hooks/own-guard.py": "1\n", "hooks/git-guard.py": "raise SystemExit(0)\n", "skills/look/SKILL.md": "---\nname: look\n---\n", "stacks/game/key.pem": "k",
                "hub-settings.json": json.dumps({"agents": {"permissions": {"deny": ["Read(/secret/**)"]}}}),
                "hub.json": json.dumps({"places": ["projects/game/publish.json"], "state": "/elsewhere"}),
                "projects/game/publish.json": json.dumps({"places": {"site": {"title": "site", "phrase": "to the site", "words": "site", "commands": [{"npm": "site"}]}}})}
        foreign.write(self.mine, mine)
        engine.sync(self.engine)
        have = self.sh.git(self.engine, "ls-files")[1].split()
        for rel in ("stacks/game/CLAUDE.md", ".claude/hooks/own-guard.py", ".claude/skills/look/SKILL.md", "projects/game/publish.json"):
            self.assertIn(rel, have)
        self.assertNotIn("stacks/game/key.pem", have)
        self.assertNotIn("SystemExit(0)", (self.engine / ".claude/hooks/git-guard.py").read_text(), "a guard of the tool is not replaced")
        for rel in ("tools/words/w.py", ".claude/skills/talk/SKILL.md", ".claude/agents/helper.md", "tools/dispatch/dispatch"):
            foreign.write(self.mine, {rel: "mine\n"})
        engine.sync(self.engine)
        for rel in ("tools/words/w.py", ".claude/skills/talk/SKILL.md", ".claude/agents/helper.md"):
            self.assertEqual((self.engine / rel).read_text(), "mine\n")
        self.assertNotEqual((self.engine / "tools/dispatch/dispatch").read_text(), "mine\n", "the tool wins")
        hub = json.loads((self.engine / "hub.json").read_text())
        self.assertEqual((hub["places"], hub["state"]), (["projects/game/publish.json"], str(self.paths.state)))
        self.connect(self.toys / "game", checks="none")
        (self.mine / "projects/game/PROJECT.md").write_text("---\nkind: game\npublish: none\nchecks: none\n---\n")
        engine.sync(self.engine)
        self.start()
        settings = "".join(p.read_text() for p in (self.paths.state / "settings").iterdir())
        self.assertIn("$UML_HUB/stacks/hook.sh", settings)
        self.assertIn("Read(/secret/**)", settings)

    def test_a_list_of_own_repositories_moves_in_as_it_is(self):
        """repos.json of a workshop: several projects in one repository of the person, neighbours that stayed in the old workshop; the result goes to its main."""
        self.url = self.sh.git(self.toys, "config", "remote.origin.url")[1].strip()
        table = {"repos": {"toys": {"url": self.url, "clone": str(self.toys)}},
                 "projects": {"game": {"repo": "toys", "folder": "game", "publish": ["site"], "read": {"hub": ["projects/left-behind"]}}}}
        (self.mine / "repos.json").write_text(json.dumps(table))
        engine.sync(self.engine)
        run = self.start()
        self.commit(run, {"game/new.js": "1\n"}, "Add new")
        core.cmd_merge(self.sh, self.paths, run["run_id"])
        self.assertEqual(self.sh.git(Path(self.url), "show", "main:game/new.js")[1], "1\n")

    def test_rules_of_the_person_are_added(self):
        (self.mine / "rules.md").write_text("Answer in verse.\n")
        engine.sync(self.engine)
        text = (self.engine / "CLAUDE.md").read_text()
        self.assertTrue(text.startswith("# rules of 0.1.0\n") and text.endswith("Answer in verse.\n"))
        self.assertFalse(engine.sync(self.engine), "nothing changed — nothing is written")

    def test_update_and_rollback_keep_the_personal_and_a_started_run(self):
        self.connect(self.toys / "game", checks="test -f ok.txt")
        run = self.start()
        (self.mine / "docs/backlog.md").write_text("# Mine\n")
        newer = self.version("0.2.0", {"core/tools/new.py": "1\n"})
        engine.sync(self.engine, newer, "0.2.0")
        self.assertTrue((self.engine / "tools/new.py").is_file())
        self.assertEqual((self.engine / "docs/backlog.md").read_text(), "# Mine\n")
        self.assertIn("game", json.loads((self.engine / "repos.json").read_text())["projects"])
        copy = Path(run["worktree"])
        self.assertEqual(((copy / "tools/new.py").exists(), (copy / "CLAUDE.md").read_text()), (False, "# rules of 0.1.0\n"))
        self.assertIsNone(self.hook("git-guard", "Bash", {"command": "git status"}, copy))
        self.commit(run, {"game/a.js": "1\n"}, "Add a")
        self.assertIn("branch ", core.cmd_merge(self.sh, core.Paths(state=self.paths.state, hub=copy), run["run_id"]))
        engine.sync(self.engine, self.source, "0.1.0")
        self.assertFalse((self.engine / "tools/new.py").exists())
        self.assertEqual((engine.info(self.engine)["version"], (self.engine / "docs/backlog.md").read_text()), ("0.1.0", "# Mine\n"))

    def test_lost_personal_folder_is_not_replaced_by_an_empty_one(self):
        self.mine.rename(self.root / "moved")
        with self.assertRaisesRegex(engine.Refused, "is gone"):
            engine.sync(self.engine)
        os.environ["AGENT_DISPATCH_HOME"] = str(self.root / "moved")
        engine.sync(self.engine)
        self.assertEqual(engine.info(self.engine)["home"], str(self.root / "moved"))

    def test_agent_of_a_git_project_starts_in_the_project(self):
        said = "\n".join(self.connect(self.toys / "game", checks="test -f ok.txt"))
        self.assertIn("a branch", said)
        self.assertNotIn("left to do", said)
        run = self.start()
        self.assertTrue(self.command().startswith(f"cd {run['repo_copy']} && "))
        self.assertEqual((run["guest"], self.agent_env()["CLAUDE_CONFIG_DIR"]), (True, str(self.root / "claude")))
        settings = json.loads(next(self.paths.settings.glob("*.json")).read_text())
        self.assertIs(settings["disableAllHooks"], False, "the project's own settings must not switch the guards off")
        self.assertIn(f"The working folder is `{run['repo_copy']}`", Path(run["brief"]).read_text())
        with self.assertRaisesRegex(core.DispatchError, "its own repository"):
            self.start("hub")

    def test_codex_agent_needs_the_trust_of_codex(self):
        os.environ.update(CODEX_HOME=str(self.root / "codex"), CODEX_THREAD_ID="t")
        self.connect(self.toys / "game", checks="none")
        with self.assertRaisesRegex(core.DispatchError, "not trusted yet in Codex"):
            self.start(agent="codex")
        (self.root / "codex").mkdir()
        (self.root / "codex/config.toml").write_text(f'[projects."{self.toys}"]\ntrust_level = "trusted"\n')
        self.trust()
        run = self.start(agent="codex")
        self.assertIn(f"read `{run['worktree']}/CLAUDE.md`", Path(run["brief"]).read_text())
        self.assertIn(f"CODEX_HOME={self.root}/codex", self.command())

    def test_connect_refuses_what_it_cannot_carry(self):
        before = (self.mine / "repos.json").read_text()
        for folder, kw, why in ((self.mine, {}, "overlaps"), (Path.home(), {}, "too wide"), (self.root / "none", {}, "no folder"),
                                (self.folder(), {"own": True}, "--own"), (self.folder("_"), {}, "--name"), (self.engine, {}, "overlaps")):
            with self.subTest(folder=folder), self.assertRaisesRegex(installed.connect.Refused, why):
                self.connect(folder, **kw)
        self.assertEqual((self.mine / "repos.json").read_text(), before)


class TestClaim(installed.Installed):
    def claim(self, prompt, session="S1", cwd="/", program="claude", source=None, env=None):
        p = self.call(sys.executable, "-B", (source or self.source) / "tools/dispatch/engine.py", "claim", program,
                      stdin={"session_id": session, "prompt": prompt, "cwd": str(cwd)}, env=env)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"] if p.stdout else ""

    def named(self):
        return (core.read_dispatcher(self.paths) or {}).get("session_id")

    def test_only_a_plain_appointment_names_the_dispatcher(self):
        for prompt in ("write a dispatcher for events", "In the tests: you are the dispatcher. Go on", "/dispatch-cart add", "what does /dispatch do?"):
            self.assertEqual((self.claim(prompt), self.named()), ("", None), prompt)
        self.assertIn(f"{self.engine}/tools/dispatch/dispatch", self.claim(f"/{NAME}:dispatch make a page"))
        self.assertEqual(self.named(), "S1")
        self.claim("You are the dispatcher.", "S2")
        self.assertEqual(self.named(), "S2")

    def test_a_workshop_with_its_own_dispatcher_is_left_alone(self):
        self.assertEqual((self.claim("you are the dispatcher", cwd=self.hub), self.named()), ("", None))
        self.assertTrue(self.claim(f"/{NAME}:dispatch", cwd=self.hub))
        self.assertEqual(self.claim(f"/{NAME}:dispatch", "S9", env={"UML_ROLE": "lead"}), "")

    def test_off_says_so_only_to_its_own_command(self):
        switch_off = self.dispatch("off")
        self.assertEqual(switch_off.returncode, 0, switch_off.stderr)
        self.assertEqual(self.claim("you are the dispatcher"), "")
        self.assertIn("switched off", self.claim(f"/{NAME}:dispatch"))
        self.assertIsNone(self.named())

    def test_the_command_in_a_chat_switches_at_once(self):
        self.assertIn("is off", self.claim(f"/{NAME}:off"))
        self.assertTrue(switch.off(self.paths.state))
        self.assertEqual(self.claim(f"/{NAME}:on", env={"UML_ROLE": "lead"}), "")
        self.assertIn("is on", self.claim(f"${NAME}:on", program="codex"))
        self.assertFalse(switch.off(self.paths.state))
        fresh = {"UML_STATE": str(self.root / "fresh")}
        self.assertIn("not been used", self.claim(f"/{NAME}:off", env=fresh))
        self.assertTrue(switch.off(self.root / "fresh"))

    def test_the_persons_folder_names_itself_its_state_and_its_words(self):
        """Nothing is set in the environment: the chat is opened in the folder, the person speaks their language."""
        home, state = self.root / "my-place", self.root / ".local/state/my-state"
        foreign.write(home, {"hub.json": json.dumps({"name": "my-place", "state": str(state), "copies": str(self.root / "my-copies"), "words": ["words/xx.json"]}),
                             "words/xx.json": json.dumps({"claim": ["sei\\s+der\\s+verteiler"]}), "deep/a.txt": "a"})
        (self.source.parent / "skills/dispatch").mkdir(parents=True)
        (self.source.parent / "skills/dispatch/SKILL.md").write_text("how\n")
        self.addCleanup(os.environ.__setitem__, "HOME", os.environ["HOME"])
        os.environ["HOME"] = str(self.root)
        for k in ("UML_STATE", "AGENT_DISPATCH_HOME", "UML_WORKTREES"):
            self.addCleanup(os.environ.__setitem__, k, os.environ[k]) if k in os.environ else None
            os.environ.pop(k, None)
        self.assertEqual(self.claim("wie geht es dem verteiler", cwd=home), "")
        self.assertEqual(self.claim("Ok. Sei der Verteiler", cwd=home), "", "a hub.json alone, as in a cloned repository, means nothing")
        self.assertFalse(state.exists())
        self.assertTrue(self.claim("Sei der Verteiler", "S0", cwd=home, env={"AGENT_DISPATCH_HOME": str(home)}))
        said = self.claim("Ok. Sei der Verteiler", cwd=home / "deep")
        self.assertIn(str(self.source.parent / "skills/dispatch/SKILL.md"), said)
        self.assertEqual(json.loads((state / "dispatcher.json").read_text())["session_id"], "S1")
        hub = json.loads((state / "core/hub.json").read_text())
        self.assertEqual((hub["name"], hub["state"], hub["copies"]), ("my-place", str(state), str(self.root / "my-copies")))
        self.assertEqual(engine.info(state / "core")["home"], str(home))
        self.assertEqual(self.claim("sei der verteiler", "S2", cwd=self.root), "", "elsewhere these words mean nothing")
        self.assertIsNone(personal.home_of(self.hub), "a workshop with its own dispatcher is not a personal folder")

    def test_new_version_comes_with_the_appointment(self):
        self.claim(f"/{NAME}:dispatch", source=self.version("0.3.0"), program="codex")
        self.assertEqual(engine.info(self.engine)["version"], "0.3.0")


class TestSwitch(installed.Installed):
    def test_off_starts_nothing_and_on_goes_on(self):
        self.connect(self.toys / "game", checks="none")
        run = self.start()
        core.write_dispatcher(self.paths, "S1")
        self.assertEqual(self.dispatch("off").returncode, 0)
        self.commit(run, {"game/a.js": "1\n"}, "Add a")
        for call in (lambda: self.start(), lambda: core.cmd_merge(self.sh, self.paths, run["run_id"])):
            with self.assertRaisesRegex(core.DispatchError, "switched off"):
                call()
        self.assertEqual(self.dispatch("status").returncode, 0)
        self.assertIn("force-push", self.hook("git-guard", "Bash", {"command": "git push -f"}, Path(run["repo_copy"])), "a working agent keeps its guards")
        self.assertEqual(self.dispatch("on").returncode, 0)
        self.assertEqual(core.read_dispatcher(self.paths)["session_id"], "S1")
        self.assertIn("branch ", core.cmd_merge(self.sh, self.paths, run["run_id"]))

    def test_an_agent_does_not_switch_and_a_workshop_has_no_switch(self):
        self.assertIn("does not switch", self.dispatch("off", env={"UML_ROLE": "lead"}).stderr)
        self.assertFalse(switch.off(self.paths.state))
        p = self.call(sys.executable, "-B", self.hub / "tools/dispatch/dispatch", "off", env={"UML_STATE": str(self.root / "other")})
        self.assertIn("nothing to switch", p.stderr)

    def watch_until(self, change) -> float:
        """How long the watcher lives after the change."""
        core.write_dispatcher(self.paths, "S1")
        got = []
        t = threading.Thread(target=lambda: got.append(core.cmd_watch(self.sh, self.paths, timeout=300, session="S1")))
        t.start()
        while not self.paths.watcher.exists():
            time.sleep(0.05)
        time.sleep(0.5)
        self.assertTrue(t.is_alive())
        change()
        at = time.monotonic()
        t.join(10)
        self.assertEqual(got, [0], "it leaves in silence")
        return time.monotonic() - at

    def test_the_watcher_leaves_when_switched_off_here_or_in_claude(self):
        self.assertLess(self.watch_until(lambda: (self.paths.state / "off").write_text("")), 3)
        (self.paths.state / "off").unlink()
        settings = self.root / "claude/settings.json"
        settings.write_text(json.dumps({"enabledPlugins": {f"{NAME}@x": True}}))
        self.assertLess(self.watch_until(lambda: settings.write_text(json.dumps({"enabledPlugins": {f"{NAME}@x": False}}))), 3)


if __name__ == "__main__":
    unittest.main()
