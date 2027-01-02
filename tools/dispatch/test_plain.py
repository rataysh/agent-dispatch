"""A project that is an ordinary folder: a snapshot, one agent at a time, the way back."""
import os
import re
import shlex
import subprocess
import sys
import time
import unittest
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import cleanup  # noqa: E402
import dispatch_core as core  # noqa: E402
import engine  # noqa: E402
import foreign  # noqa: E402
import installed  # noqa: E402
import plain  # noqa: E402
import undo  # noqa: E402


class TestPlain(installed.Installed):
    def setUp(self):
        super().setUp()
        self.notes = self.folder()
        self.said = self.connect(self.notes, checks="test -f a.txt")

    def live(self, *runs):
        self.sh.terminals = [{"handle": r["terminal"], "paneKey": r["pane"]} for r in runs]

    def test_the_agent_works_in_the_folder_and_nowhere_else(self):
        run = self.start("notes")
        self.assertTrue(self.command().startswith(f"cd {self.notes} && "))
        self.assertEqual(sorted(p.name for p in self.notes.iterdir()), ["a.txt", "deep"], "nothing of ours in the folder")
        for path, allowed in ((self.notes / "new.txt", True), (self.root / "mine/rules.md", False), (Path(run["worktree"]) / "CLAUDE.md", False),
                              (self.toys / "game/ok.txt", False), (self.paths.state / "problems/x.md", True),
                              (self.paths.state / "work" / run["run_id"] / "a.py", True), (self.paths.state / "work/other-1/a.py", False)):
            self.assertEqual(self.hook("scope-guard", "Write", {"file_path": str(path)}, self.notes) is None, allowed, path)
        brief = Path(run["brief"]).read_text()
        self.assertIn(f"dispatch undo {run['run_id']}", brief)
        self.assertNotIn("Commit", brief.split("## The project is an ordinary folder")[1])

    def test_nothing_is_sent_from_the_folder(self):
        """No merge here, so no search for secrets either: another remote of the folder is not a way out."""
        run = self.start("notes")
        for command in ("git push public main", f"git -C {self.notes} push", "gh repo create x --public --source . --push", "gh gist create a.txt", "gh release create v1"):
            self.assertIsNotNone(self.hook("git-guard", "Bash", {"command": command}, self.notes), command)
        for command in ("git status", "git log --oneline", "gh pr list"):
            self.assertIsNone(self.hook("git-guard", "Bash", {"command": command}, self.notes), command)
        self.assertIn("do not push", Path(run["brief"]).read_text())

    def test_one_agent_at_a_time(self):
        first = self.start("notes")
        self.live(first)
        self.connect(self.notes / "deep", name="inner")
        self.trust(self.notes, self.notes / "deep")
        for project in ("notes", "inner"):
            with self.assertRaisesRegex(core.DispatchError, "one agent at a time"):
                self.start(project)
        with self.assertRaisesRegex(core.DispatchError, "first `dispatch stop"):
            undo.cmd_undo(self.sh, self.paths, first["run_id"], "code")
        for kw in ({"role": "worker", "scope": "x", "done": "x"}, {"scope": "deep"}):
            with self.assertRaisesRegex(core.DispatchError, "one agent at a time"):
                self.start("notes", **kw)
        self.status(first, state="done", nothing_to_ship="in the folder")
        self.assertNotEqual(self.start("notes")["run_id"], first["run_id"])
        self.assertEqual(core.load_run(self.paths, first["run_id"])["state"], "stopped")

    def test_accepted_only_with_a_green_check(self):
        run = self.start("notes")
        self.status(run, state="done", nothing_to_ship="the work is in the folder")
        self.assertIn("passed", core.cmd_merge(self.sh, self.paths, run["run_id"]))
        self.assertEqual(core.load_run(self.paths, run["run_id"])["state"], "merged")
        (self.notes / "a.txt").unlink()
        with self.assertRaisesRegex(core.DispatchError, "failed"):
            core.cmd_merge(self.sh, self.paths, run["run_id"])

    def test_a_codex_lead_is_told_one_thing_and_the_dispatcher_accepts(self):
        """Its sandbox cannot write the run's state: it neither commits nor merges, and does not say that there is nothing to accept."""
        foreign.write(self.root, {"codex/config.toml": f'[projects."{self.notes}"]\ntrust_level = "trusted"\n'})
        with mock.patch.dict(os.environ, {"CODEX_HOME": str(self.root / "codex")}):
            run = self.start("notes", agent="codex")
        brief = Path(run["brief"]).read_text()
        ours = brief.split("## Your program is codex")[1]
        self.assertNotIn("problems/", brief.split("## Paths")[1], "its sandbox is closed to the journal")
        self.assertNotIn("$UML_STATE/problems", ours)
        for wrong in ("Commit to your branch", "Finished — `\"$UML_HUB", "`nothing_to_ship: the work is in the folder`", "write only to your copy", "subagents of this chat"):
            self.assertNotIn(wrong, ours)
        for right in ("no commits", "stronger than what the brief says", "without a line `nothing_to_ship`", "the dispatcher runs the checks and accepts", "write only to the folder"):
            self.assertIn(right, ours)
        self.status(run, state="done", shipped="none")
        self.assertIn(f"dispatch merge {run['run_id']}", "\n".join(core.cmd_recover(self.sh, self.paths)))
        ran = self.root / "ran"
        card = self.mine / "projects/notes/PROJECT.md"
        card.write_text(card.read_text().replace("test -f a.txt", f"echo x >> {ran}"))
        engine.sync(self.engine)
        self.assertIn("passed", core.cmd_merge(self.sh, self.paths, run["run_id"]))
        self.assertEqual(ran.read_text(), "x\n", "the checks ran once")
        self.assertFalse((self.notes / ".git").exists())
        self.assertIn('merge`: it runs `checks`', Path(self.claude_brief()).read_text())

    def test_the_brief_names_the_card_that_is_there(self):
        text = Path(self.claude_brief()).read_text().split("## The project is an ordinary folder")[1]
        self.assertIn("stronger than what the brief says", text)
        command = re.search(r"`(git -C \S+ show \S+)`", text)[1]
        shown = subprocess.run(["git", "-C", str(self.engine), *shlex.split(command)[3:]], capture_output=True, text=True)
        self.assertIn("test -f a.txt", shown.stdout, shown.stderr)

    def claude_brief(self) -> str:
        return self.start("notes")["brief"]

    def test_old_snapshots_go_and_an_untrusted_folder_waits(self):
        runs = []
        for _ in range(plain.KEEP + 2):
            self.live()
            runs.append(self.start("notes"))
        kept = [r for r in runs if Path(r["plain"]["snapshot"]).is_dir()]
        self.assertEqual(len(kept), plain.KEEP)
        with self.assertRaisesRegex(core.DispatchError, "is gone"):
            undo.cmd_undo(self.sh, self.paths, runs[0]["run_id"], None)
        self.trust()
        with self.assertRaisesRegex(core.DispatchError, "not trusted yet in Claude Code"):
            self.start("notes")

    def test_a_start_that_failed_costs_no_older_snapshot(self):
        runs = []
        for _ in range(plain.KEEP):
            self.live()
            runs.append(self.start("notes"))
        self.live()
        with mock.patch.object(self.sh, "term", side_effect=core.DispatchError("no terminal")), mock.patch.object(plain, "free"), self.assertRaises(core.DispatchError):
            self.start("notes")
        self.assertTrue(all(Path(r["plain"]["snapshot"]).is_dir() for r in runs))

    def test_the_lead_of_a_folder_may_ask_a_researcher_and_nobody_else(self):
        lead = self.start("notes")
        me = {"UML_ROLE": "lead", "UML_RUN": lead["run_id"], "UML_SCOPE": ""}
        with mock.patch.dict(os.environ, me), mock.patch.object(core, "open_restricted"):
            run = self.start("notes", role="research", agent="codex")
            self.assertEqual((run["role"], run["parent"]), ("research", lead["run_id"]))
            with mock.patch.dict(os.environ, UML_ROLE="research", UML_RUN=self.start("notes", role="research")["run_id"]), self.assertRaises(core.DispatchError):
                self.start("notes", role="research", agent="codex")
            for project, role in (("notes", "lead"), ("notes", "worker"), ("toys", "lead"), ("toys", "research")):
                with self.subTest(project=project, role=role), self.assertRaises(core.DispatchError):
                    self.start(project, role=role)

    def research(self, agent):
        with mock.patch.object(core, "open_restricted") as asked:
            run = self.start("notes", role="research", agent=agent)
        self.assertEqual(asked.called, agent == "codex")
        return run

    def test_researchers_read_their_own_copies_at_the_same_time(self):
        lead = self.start("notes")
        self.live(lead)
        runs = {agent: (self.research(agent), self.command()) for agent in ("codex", "antigravity")}
        for agent, (run, cmd) in runs.items():
            at = Path(run["disposable"]["at"])
            self.assertEqual((at / "deep/b.txt").read_text(), "two\n")
            self.assertTrue(at.is_relative_to(run["worktree"]))
            self.assertNotIn("plain", run, "the folder is not taken")
            self.assertIn(f"The project: `{at}`", Path(run["brief"]).read_text())
            self.assertNotIn("UML_PLAIN", cmd)
            with self.assertRaisesRegex(core.DispatchError, "nothing to undo"):
                undo.cmd_undo(self.sh, self.paths, run["run_id"], "code")
        run, cmd = runs["codex"]
        words = shlex.split(cmd)
        self.assertEqual(words[:2], ["cd", run["disposable"]["at"]])
        self.assertNotIn("--sandbox", words, "Codex would ignore the closed folders")
        self.assertIn(f'projects={{"{run["disposable"]["at"]}"={{trust_level="untrusted"}}}}', words)
        rights = next(w for w in words if w.startswith("permissions.reader="))
        for name in ("briefs", "reports", "status", "terms", "runs"):
            self.assertIn(f'"{self.paths.state / name}"="deny"', rights)
        self.assertIn(f'"{run["report"]}"="write"', rights)
        self.assertIn(f'"{run["brief"]}"="read"', rights)
        self.assertIn("your own brief is open", words[-1])
        run, cmd = runs["antigravity"]
        self.assertFalse(cmd.startswith("cd "), "its hooks are in the root of our copy")
        self.assertTrue((Path(run["worktree"]) / ".agents/hooks.json").is_file())
        reads = dict(w.split("=", 1) for w in shlex.split(cmd) if w.startswith("UML_READS="))["UML_READS"].split(os.pathsep)
        self.assertEqual(reads, [run["worktree"], run["brief"], run["status_file"], run["report"], run["report"][:-3] + "-sources.md"])
        self.status(lead, state="done", nothing_to_ship="in the folder")
        self.live(*(r for r, _ in runs.values()))
        self.start("notes")  # researchers at work do not hold the folder

    def test_a_claude_researcher_is_not_told_to_change_or_accept(self):
        run = self.start("notes", role="research")
        ours = Path(run["brief"]).read_text().split("## The project is an ordinary folder")[1]
        for wrong in ("you change", "merge", "undo", "commit", "branch"):
            self.assertNotIn(wrong, ours)
        self.assertIn("if they are there", ours)

    def test_a_copy_that_failed_leaves_nothing(self):
        with mock.patch.object(plain, "changes", lambda *a: {"a.txt": "changed"}), self.assertRaisesRegex(core.DispatchError, "was changing"):
            self.research("codex")
        self.assertEqual([p for p in (self.root / "copies").glob("*") if p.is_dir()], [])
        self.assertEqual(core.load_runs(self.paths), [])

    def test_antigravity_only_reads(self):
        for kw in ({"role": "lead"}, {"role": "worker", "scope": "x", "done": "x"}):
            with self.assertRaisesRegex(core.DispatchError, "only reads"):
                self.start("notes", agent="antigravity", **kw)

    def test_the_researchers_copy_goes_whatever_is_in_it(self):
        run = self.research("codex")
        at = Path(run["disposable"]["at"])
        (at / "left.txt").write_text("x")
        (at / "closed").mkdir()
        (at / "closed/y").write_text("y")
        (at / "closed").chmod(0o555)
        (at / ".git").mkdir()
        self.status(run, state="done", nothing_to_ship="report")
        Path(run["report"]).parent.mkdir(exist_ok=True)
        Path(run["report"]).write_text("report")
        self.live()
        with mock.patch.object(cleanup.rules, "open_paths", lambda: ["/else"]):
            said = cleanup.sweep(self.sh, self.paths, core.snapshot(self.sh), now=time.time() + 1e5, sleep=lambda s: None)
        self.assertEqual(said, {run["run_id"]: ""})
        self.assertFalse(Path(run["worktree"]).exists())
        self.assertEqual((self.notes / "a.txt").read_text(), "one\n")

    def test_codex_gets_only_the_answer_that_grants_nothing(self):
        chat = ["  >_ OpenAI Codex (v1)"]
        asks = ["  Folder access", "  /x/pro", "  ject", "", "  Config and hooks stay disabled.", "", "› 1. Open restricted", "  2. Back to Agent Command Center", "", "  enter continue · esc back", ""]
        began = [f"› {core.TOOK} x"]
        for screens, sent in (([[], chat, asks, [], began], 1), ([asks] * 5 + [began], 2),  # a key pressed too early is lost: once more after a pause
                              ([["› 1. Yes, I trust this folder"]], 0), ([[*began, "log: › 1. Open restricted"]] * 2, 0), ([[*asks, *began]], 0),
                              ([["log: › 1. Open restricted"]], 0), ([["› 1. Open restricted"]], 0), ([[*asks, "$ "]], 0), ([[x.replace("/x/pro", "/y/pro") for x in asks]], 0)):
            sh, left = mock.Mock(), list(screens)
            sh.term.side_effect = lambda *a: {"terminal": {"tail": left.pop(0) if len(left) > 1 else left[0]}} if a[1] == "read" else {}
            with self.subTest(screens=screens):
                self.assertEqual(core.open_restricted(sh, self.paths, {"terminal": "own_1", "cwd": "/x/project"}, wait=8, sleep=lambda s: None), bool(sent))
                self.assertEqual(sum(c.args[1] == "send" for c in sh.term.call_args_list), sent)


class TestInAWorkshop(foreign.World):
    """A workshop that is a repository of its own: antigravity leads there, but not in an ordinary folder."""

    def test_antigravity_is_refused_with_words(self):
        notes = self.root / "notes"
        foreign.write(notes, {"a.txt": "one\n"})
        self.push(self.hub, "card", {"projects/notes/PROJECT.md": "---\npublish: none\nchecks: none\n---\n"})
        self.relist(lambda d: d.update(folders={"notes": {"path": str(notes)}}))
        self.trust(self.toys, notes)
        with self.assertRaisesRegex(core.DispatchError, "antigravity only reads an ordinary folder"):
            self.start("notes", agent="antigravity")
        self.assertEqual(core.load_runs(self.paths), [])


if __name__ == "__main__":
    unittest.main()
