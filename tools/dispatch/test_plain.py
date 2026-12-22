"""A project that is an ordinary folder: a snapshot, one agent at a time, the way back."""
import os
import shlex
import sys
import time
import unittest
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import cleanup  # noqa: E402
import dispatch_core as core  # noqa: E402
import installed  # noqa: E402
import plain  # noqa: E402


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
                              (self.toys / "game/ok.txt", False), (self.paths.state / "problems/x.md", True)):
            self.assertEqual(self.hook("scope-guard", "Write", {"file_path": str(path)}, self.notes) is None, allowed, path)
        brief = Path(run["brief"]).read_text()
        self.assertIn(f"dispatch undo {run['run_id']}", brief)
        self.assertNotIn("Commit", brief.split("## The project is an ordinary folder")[1])

    def test_undo_brings_everything_back(self):
        (self.notes / "link").symlink_to("a.txt")
        (self.notes / "empty").mkdir()
        os.chmod(self.notes / "a.txt", 0o755)
        before = plain.look(self.notes)
        run = self.start("notes")
        (self.notes / "a.txt").write_text("spoiled\n")
        os.chmod(self.notes / "a.txt", 0o644)
        (self.notes / "deep/b.txt").unlink()
        (self.notes / "deep").rmdir()
        (self.notes / "deep").write_text("a file instead of a folder\n")
        (self.notes / "link").unlink()
        (self.notes / "link").mkdir()
        (self.notes / "new/x").mkdir(parents=True)
        (self.notes / "empty").rmdir()
        self.live()
        said = plain.cmd_undo(self.sh, self.paths, run["run_id"], False)
        self.assertIn("- changed: a.txt", said)
        self.assertEqual((self.notes / "a.txt").read_text(), "spoiled\n", "without --apply it only shows")
        said = plain.cmd_undo(self.sh, self.paths, run["run_id"], True)
        self.assertEqual({k: v.st_mode for k, v in plain.look(self.notes).items()}, {k: v.st_mode for k, v in before.items()})
        self.assertEqual(((self.notes / "a.txt").read_text(), (self.notes / "deep/b.txt").read_text(), os.readlink(self.notes / "link")), ("one\n", "two\n", "a.txt"))
        aside = Path(said[-1].removeprefix("What was there: "))
        self.assertEqual((aside / "a.txt").read_text(), "spoiled\n", "what was taken away is kept")

    def test_one_agent_at_a_time(self):
        first = self.start("notes")
        self.live(first)
        self.connect(self.notes / "deep", name="inner")
        self.trust(self.notes, self.notes / "deep")
        for project in ("notes", "inner"):
            with self.assertRaisesRegex(core.DispatchError, "one agent at a time"):
                self.start(project)
        with self.assertRaisesRegex(core.DispatchError, "first `dispatch stop"):
            plain.cmd_undo(self.sh, self.paths, first["run_id"], True)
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

    def test_old_snapshots_go_and_an_untrusted_folder_waits(self):
        runs = []
        for _ in range(plain.KEEP + 2):
            self.live()
            runs.append(self.start("notes"))
        kept = [r for r in runs if Path(r["plain"]["snapshot"]).is_dir()]
        self.assertEqual(len(kept), plain.KEEP)
        with self.assertRaisesRegex(core.DispatchError, "is gone"):
            plain.cmd_undo(self.sh, self.paths, runs[0]["run_id"], False)
        self.trust()
        with self.assertRaisesRegex(core.DispatchError, "not trusted yet in Claude Code"):
            self.start("notes")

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
                plain.cmd_undo(self.sh, self.paths, run["run_id"], True)
        run, cmd = runs["codex"]
        words = shlex.split(cmd)
        self.assertEqual(words[:2], ["cd", run["disposable"]["at"]])
        self.assertNotIn("--sandbox", words, "Codex would ignore the closed folders")
        self.assertIn(f'projects={{"{run["disposable"]["at"]}"={{trust_level="untrusted"}}}}', words)
        rights = next(w for w in words if w.startswith("permissions.reader="))
        for name in ("reports", "status", "terms", "runs"):
            self.assertIn(f'"{self.paths.state / name}"="deny"', rights)
        self.assertIn(f'"{run["report"]}"="write"', rights)
        run, cmd = runs["antigravity"]
        self.assertFalse(cmd.startswith("cd "), "its hooks are in the root of our copy")
        self.assertTrue((Path(run["worktree"]) / ".agents/hooks.json").is_file())
        reads = dict(w.split("=", 1) for w in shlex.split(cmd) if w.startswith("UML_READS="))["UML_READS"].split(os.pathsep)
        self.assertEqual(reads, [run["worktree"], run["brief"], run["status_file"], run["report"]])
        self.status(lead, state="done", nothing_to_ship="in the folder")
        self.live(*(r for r, _ in runs.values()))
        self.start("notes")  # researchers at work do not hold the folder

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
        chat, asks = ["  >_ OpenAI Codex (v1)"], ["  Folder access", "› 1. Open restricted", "  2. Back"]
        for screens, sent in (([[], chat, asks, asks, [], [f"› {core.TOOK} x"]], 2), ([["› 1. Yes, I trust this folder"]] * 9, 0)):
            sh, screens = mock.Mock(), list(screens)
            sh.term.side_effect = lambda *a: {"terminal": {"tail": screens.pop(0) if len(screens) > 1 else screens[0]}} if a[1] == "read" else {}
            self.assertEqual(core.open_restricted(sh, {"terminal": "own_1"}, wait=8, sleep=lambda s: None), bool(sent))
            self.assertEqual(sum(c.args[1] == "send" for c in sh.term.call_args_list), sent)


if __name__ == "__main__":
    unittest.main()
