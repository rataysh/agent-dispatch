"""The workshop's name in one place: change hub.json and the state, the folder of copies and what the tools see change too."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workshop  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


class WorkshopTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.hub = Path(tmp.name).resolve() / "hub"
        self.hub.mkdir()

    def config(self, **data):
        (self.hub / "hub.json").write_text(json.dumps(data))

    def test_everything_follows_the_name(self):
        home = Path.home()
        self.assertEqual(workshop.state_dir({}, self.hub), home / ".local/state" / workshop.BASE)
        self.config(name="my-hub")
        self.assertEqual(workshop.state_dir({}, self.hub), home / ".local/state/my-hub")
        self.assertEqual(workshop.copies_dir({}, self.hub), home / "orca/workspaces/my-hub")
        self.config(name="my-hub", state="~/s", copies="/w")
        self.assertEqual((workshop.state_dir({}, self.hub), workshop.copies_dir({}, self.hub)), (home / "s", Path("/w")))
        env = {"UML_STATE": "/a", "UML_WORKTREES": "/b"}
        self.assertEqual((workshop.state_dir(env, self.hub), workshop.copies_dir(env, self.hub)), (Path("/a"), Path("/b")))

    def test_broken_file_is_said_and_not_replaced_by_the_default(self):
        for text in ("{", "[]", '{"nmae": "x"}', '{"name": "a/b"}', '{"name": 1}', '{"state": "x"}', '{"terminals": "tmux"}'):
            (self.hub / "hub.json").write_text(text)
            with self.subTest(text=text), self.assertRaisesRegex(workshop.Broken, "hub.json"):
                workshop.state_dir({}, self.hub)

    def test_main_copy_of_a_worktree(self):
        def git(*args):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=self.hub, check=True, capture_output=True)
        git("init", "-b", "main")
        git("commit", "--allow-empty", "-m", "x")
        git("worktree", "add", str(self.hub.parent / "copy"), "-b", "b")
        self.assertEqual(workshop.main_copy(self.hub), self.hub)
        self.assertEqual(workshop.main_copy(self.hub.parent / "copy"), self.hub)

    def test_tools_see_another_name(self):
        """Another name: the dispatcher, hooks, copies, cleanup and retro look into the folders of that name."""
        for folder in ("retro", "worktree", "worktree-gc"):
            sys.path.insert(0, str(REPO / "tools" / folder))
        sys.path.insert(0, str(REPO / ".claude/hooks"))
        import chats, dispatch_core, fixes, hooklib, rules, spend, worktree  # noqa: E401
        self.config(name="other")
        env = {k: v for k, v in os.environ.items() if k not in ("UML_STATE", "UML_WORKTREES")}
        with mock.patch.object(workshop, "HUB", self.hub), mock.patch.dict(os.environ, env, clear=True):
            state, copies = Path.home() / ".local/state/other", Path.home() / "orca/workspaces/other"
            self.assertEqual({dispatch_core.Paths().state, hooklib.state_dir(), rules.state_root()}, {state})
            self.assertEqual(fixes.path(), str(state / "retro/fixes.json"))
            self.assertEqual({worktree.worktrees_root(), rules.worktrees_root()}, {copies})
            chat = chats.folder_name(copies / "demo-a-1221-120000")
            self.assertEqual(spend.run_of(chat).group(1), "demo-a")
            base = self.hub / "chats"
            for name in (chat, chats.folder_name(Path.home() / "orca/workspaces/foreign/x")):
                (base / name).mkdir(parents=True)
            self.assertEqual(chats.workshop_dirs(str(base)), [str(base / chat)])

    def test_the_name_is_written_once(self):
        """The name of the core and this workshop's own name are not repeated in the code of the core."""
        words = {workshop.BASE, workshop.name(), workshop.state_dir({}).name}
        for root in ("tools/dispatch", "tools/agent-hooks", "tools/worktree", "tools/worktree-gc", "tools/retro", "tools/repo-hygiene",
                     "tools/stack", ".claude/hooks", ".agents"):
            for path in (REPO / root).rglob("*"):
                if path.suffix in (".py", ".sh", ".json", "") and path.is_file() and path.name != "workshop.py":
                    text = path.read_text(errors="replace")
                    with self.subTest(path=str(path.relative_to(REPO))):
                        self.assertEqual([w for w in words if w in text], [])


if __name__ == "__main__":
    unittest.main()
