"""build.py: the plugin is made of the core, nothing extra is in it, the hooks are silent in every chat but the dispatcher's."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402


class PluginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.root = Path(cls.tmp.name).resolve()
        cls.dest = cls.root / "market"
        cls.plugin = build.build(cls.dest)

    def json(self, rel: str) -> dict:
        return json.loads((self.plugin / rel).read_text())

    def test_composition(self):
        files = {p.relative_to(self.plugin).as_posix() for p in self.plugin.rglob("*") if p.is_file()}
        for rel in ("core/tools/dispatch/engine.py", "core/.claude/hooks/recall.py", "core/CLAUDE.md", "README.md", "LICENSE", "hooks/hook.sh", "skills/off/agents/openai.yaml"):
            self.assertIn(rel, files)
        extra = [f for f in files if re.search(r"(^|/)test|/retro/|prebuilt|english|script-failure|/demo/|/parts/|repos\.json|INSTALL|backlog\.md|hub\.json", f)]
        self.assertEqual(extra, [])

    def test_manifests_name_what_is_there(self):
        self.assertEqual(json.loads((self.dest / ".claude-plugin/marketplace.json").read_text())["plugins"][0]["source"], "./plugins/agent-dispatch")
        codex = self.json(".codex-plugin/plugin.json")
        self.assertTrue((self.plugin / codex["hooks"]).is_file())
        self.assertEqual(codex["version"], self.json(".claude-plugin/plugin.json")["version"])

    def test_only_the_person_calls_the_skills(self):
        for path in (self.plugin / "skills").glob("*/SKILL.md"):
            self.assertIn("\ndisable-model-invocation: true\n", path.read_text().split("\n---\n")[0] + "\n", path)

    def test_every_guard_of_the_workshop_chat_is_there_and_codex_has_no_watcher(self):
        chat = (build.REPO / "tools/dispatch/chat-settings.json").read_text()
        ours = json.dumps(self.json("hooks/hooks.json"))
        for name in set(re.findall(r"/([\w-]+-guard)\.py", chat)):
            self.assertIn(name, ours)
            self.assertTrue((self.plugin / f"core/.claude/hooks/{name}.py").is_file(), name)
        self.assertIn("asyncRewake", ours)
        self.assertNotIn("Stop", self.json("hooks/codex.json")["hooks"])

    def test_retro_comes_only_when_asked_and_a_foreign_folder_is_kept(self):
        dest = self.root / "more"
        made = build.build(dest, ("retro",))
        self.assertTrue((made / "skills/retro/SKILL.md").is_file() and (made / "core/tools/retro").is_dir())
        self.assertFalse((build.build(dest) / "skills/retro").exists())
        (dest / "mine.txt").write_text("mine")
        with self.assertRaisesRegex(build.Refused, "not empty"):
            build.build(dest)

    def hook(self, *args: str, state: Path, **data) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if not k.startswith("UML_")} | {"UML_STATE": str(state), "AGENT_DISPATCH_HOME": str(state.with_name("mine"))}
        return subprocess.run(["sh", str(self.plugin / "hooks/hook.sh"), *args], input=json.dumps(data), capture_output=True, text=True, env=env)

    def test_ordinary_chats_hear_nothing_and_the_dispatcher_is_guarded(self):
        state = self.root / "live/state"
        state.parent.mkdir()
        push = {"tool_name": "Bash", "tool_input": {"command": "git push --force"}, "cwd": str(self.root)}
        self.assertEqual(self.hook("prompt", state=state, session_id="S1", prompt="fix the dispatcher").stdout, "")
        self.assertFalse(state.exists(), "nothing is written before the person asks")
        self.assertIn("This chat is the dispatcher", self.hook("prompt", state=state, session_id="S1", prompt="/agent-dispatch:dispatch").stdout)
        guards = ("guards", "git-guard", "publish-guard")
        denied = self.hook(*guards, state=state, session_id="S1", **push)
        self.assertTrue(denied.returncode == 2 or "deny" in denied.stdout, denied)
        for args, session in ((guards, "S2"), (("start",), "S2"), (("watch", "5"), "S2")):
            quiet = self.hook(*args, state=state, session_id=session, **push)
            self.assertEqual((quiet.returncode, quiet.stdout, quiet.stderr), (0, "", ""), args)
        self.assertIn("The command:", self.hook("start", state=state, session_id="S1", source="compact").stdout)
        (state / "off").write_text("")
        self.assertEqual(self.hook(*guards, state=state, session_id="S1", **push).stdout, "")

    def test_the_persons_folder_needs_no_environment(self):
        """The words are in the person's language, the state is named in the folder's hub.json; next door the same hook is silent."""
        home, state, near = (self.root / "own" / n for n in ("place", "state", "near"))
        (home / "words").mkdir(parents=True)
        near.mkdir()
        (home / "hub.json").write_text(json.dumps({"name": "place", "state": str(state), "copies": str(self.root / "own/copies"), "words": ["words/xx.json"]}, indent=2))
        (home / "words/xx.json").write_text(json.dumps({"claim": ["sei\\s+der\\s+verteiler"]}))
        env = {k: v for k, v in os.environ.items() if not k.startswith("UML_") and k not in ("AGENT_DISPATCH_HOME", "CLAUDE_PROJECT_DIR")} | {"HOME": str(self.root / "own")}

        def hook(cwd, *args, **data):
            return subprocess.run(["sh", str(self.plugin / "hooks/hook.sh"), *args], input=json.dumps({"session_id": "S1", "cwd": str(cwd), **data}), capture_output=True, text=True, env=env, cwd=cwd)
        self.assertEqual(hook(near, "prompt", prompt="Sei der Verteiler").stdout, "")
        self.assertFalse(state.exists())
        self.assertIn(f"{state}/core/tools/dispatch/dispatch", hook(home, "prompt", prompt="Sei der Verteiler").stdout)
        push = {"tool_name": "Bash", "tool_input": {"command": "git push --force"}}
        denied = hook(home, "guards", "git-guard", **push)
        self.assertTrue(denied.returncode == 2 or "deny" in denied.stdout, denied)
        self.assertEqual(hook(near, "guards", "git-guard", **push).stdout, "")


if __name__ == "__main__":
    unittest.main()
